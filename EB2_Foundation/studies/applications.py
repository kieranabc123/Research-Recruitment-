import logging

from django.core.mail import send_mail
from django.db.models import Count, Prefetch, Q
from django.utils import timezone

from .matching import check_eligibility, eligible_studies, study_reasons
from .models import Application, Study

logger = logging.getLogger("studies")


# The message the page shows when the rules say no
class ApplicationError(Exception):
    pass


# how many places are left, or None when the study has no limit
def spaces_left(study):
    if not study.max_participants:
        return None
    accepted = study.applications.filter(status=Application.Status.ACCEPTED).count()
    return max(study.max_participants - accepted, 0)


# a study is full when its accepted applications reach max_participants
def study_is_full(study):
    return spaces_left(study) == 0


# a researcher's studies with the numbers the dashboard shows, counted in one go
def researcher_studies_with_counts(researcher):
    applications = Application.objects.select_related("participant").order_by("-applied_at")
    studies = list(
        Study.objects.filter(researcher=researcher)
        .annotate(
            applicant_count=Count("applications"),
            accepted_count=Count("applications", filter=Q(applications__status=Application.Status.ACCEPTED)),
        )
        .prefetch_related(Prefetch("applications", queryset=applications))
    )
    for study in studies:
        study.spaces = (
            max(study.max_participants - study.accepted_count, 0) if study.max_participants else None
        )
    return studies


# the three numbers on a participant's dashboard
def participant_numbers(user):
    applications = Application.objects.filter(participant=user)
    return {
        "pending_count": applications.filter(status=Application.Status.PENDING).count(),
        "accepted_count": applications.filter(status=Application.Status.ACCEPTED).count(),
        "open_count": len(eligible_studies(user.profile)) if user.profile.is_complete else 0,
    }


# Apply: the checks run in this order and the first one that fails stops the application
def apply_to_study(user, study, consent_given):
    profile = user.profile
    application = Application.objects.filter(participant=user, study=study).first()

    if application and application.status != Application.Status.WITHDRAWN:
        raise ApplicationError("You have already applied to this study.")
    if not profile.is_complete:
        raise ApplicationError("Complete your profile before applying.")
    if not study_reasons(study)[0]:
        raise ApplicationError("This study is not taking applications.")
    if not check_eligibility(profile, study)[0]:
        raise ApplicationError("You do not meet the requirements for this study.")
    if study.consent_text and not consent_given:
        raise ApplicationError("Tick the consent box to apply.")
    if study_is_full(study):
        raise ApplicationError("This study is full.")

    if application is None:
        application = Application(participant=user, study=study)
    # a withdrawn application starts again as pending
    application.status = Application.Status.PENDING
    # we only record consent when the study has a consent form to agree to
    application.consented_at = timezone.now() if study.consent_text else None
    application.save()

    logger.info("application made: %r to %r", user.username, study.title)
    return application


# Decide: only a pending application can be decided, and nobody is accepted into a full study
def decide_application(application, accept):
    if application.status != Application.Status.PENDING:
        raise ApplicationError("This application has already been decided.")
    if accept and study_is_full(application.study):
        raise ApplicationError("This study is full.")

    application.status = Application.Status.ACCEPTED if accept else Application.Status.REJECTED
    application.save()
    logger.info(
        "application %s: %r to %r",
        application.status,
        application.participant.username,
        application.study.title,
    )

    # tell the participant, the email prints in the terminal while we develop
    send_mail(
        subject=f"Your application to {application.study.title} was {application.status}",
        message=f"The researcher has {application.status} your application to {application.study.title}.",
        from_email=None,
        recipient_list=[application.participant.email],
    )


# Withdraw: only pending and accepted applications can be withdrawn
def withdraw_application(application):
    if application.status not in (Application.Status.PENDING, Application.Status.ACCEPTED):
        raise ApplicationError("This application cannot be withdrawn.")

    application.status = Application.Status.WITHDRAWN
    application.save()
    logger.info(
        "application withdrawn: %r from %r", application.participant.username, application.study.title
    )
