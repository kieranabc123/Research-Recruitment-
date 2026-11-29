import csv

from django.contrib import messages
from django.db.models import Count, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from accounts.permissions import role_required

from .applications import (
    ApplicationError,
    apply_to_study,
    decide_application,
    spaces_left,
    study_is_full,
    withdraw_application,
)
from .forms import StudyForm
from .matching import check_eligibility, eligible_studies, study_reasons
from .models import Application, Study


# Participant pages: find a study, apply, see and withdraw applications
# only the studies they qualify for, and only once their profile is complete
@role_required("participant")
def study_list(request):
    profile = request.user.profile
    studies = eligible_studies(profile) if profile.is_complete else []
    return render(
        request, "studies/study_list.html", {"studies": studies, "profile_complete": profile.is_complete}
    )


# also says why there is no Apply button when the person can't apply
@role_required("participant")
def study_detail(request, pk):
    study = get_object_or_404(Study, pk=pk, status=Study.Status.OPEN)
    profile = request.user.profile
    context = {
        "study": study,
        "application": Application.objects.filter(participant=request.user, study=study).first(),
        "profile_complete": profile.is_complete,
        "eligible": profile.is_complete and check_eligibility(profile, study)[0],
        "taking_applications": study_reasons(study)[0],
        "full": study_is_full(study),
        "spaces_left": spaces_left(study),
    }
    return render(request, "studies/study_detail.html", context)


@role_required("participant")
@require_POST
def study_apply(request, pk):
    study = get_object_or_404(Study, pk=pk, status=Study.Status.OPEN)
    try:
        apply_to_study(request.user, study, request.POST.get("consent") == "on")
    except ApplicationError as error:
        messages.error(request, str(error))
        return redirect("pages:study_detail", pk=pk)
    messages.success(request, "Your application has been sent.")
    return redirect("pages:my_applications")


@role_required("participant")
def my_applications(request):
    applications = Application.objects.filter(participant=request.user).select_related("study")
    return render(request, "studies/my_applications.html", {"applications": applications})


@role_required("participant")
@require_POST
def application_withdraw(request, pk):
    application = get_object_or_404(Application, pk=pk, participant=request.user)
    try:
        withdraw_application(application)
    except ApplicationError as error:
        messages.error(request, str(error))
    else:
        messages.success(request, "Your application has been withdrawn.")
    return redirect("pages:my_applications")


# Researcher pages: their studies, the applicants, and accept or reject
@role_required("researcher", approved=True)
def researcher_studies(request):
    studies = Study.objects.filter(researcher=request.user).annotate(
        applicant_count=Count("applications"),
        accepted_count=Count("applications", filter=Q(applications__status="accepted")),
    )
    return render(request, "studies/researcher_studies.html", {"studies": studies})


@role_required("researcher", approved=True)
def study_applicants(request, pk):
    study = get_object_or_404(Study, pk=pk, researcher=request.user)
    applications = Application.objects.filter(study=study).select_related("participant")
    return render(request, "studies/study_applicants.html", {"study": study, "applications": applications})


# a cell that starts with one of these could run as a formula when the file is opened in a spreadsheet
def _safe_cell(value):
    value = str(value)
    return "'" + value if value[:1] in ("=", "+", "-", "@") else value


# only the accepted participants, with just what a researcher needs to contact them
@role_required("researcher", approved=True)
def study_export(request, pk):
    study = get_object_or_404(Study, pk=pk, researcher=request.user)
    accepted = Application.objects.filter(study=study, status=Application.Status.ACCEPTED).select_related(
        "participant"
    )

    response = HttpResponse(content_type="text/csv")
    response["Content-Disposition"] = f'attachment; filename="study-{study.pk}-accepted.csv"'
    writer = csv.writer(response)
    writer.writerow(["Username", "Email", "Applied", "Consented"])
    for application in accepted:
        consented = application.consented_at.strftime("%Y-%m-%d %H:%M") if application.consented_at else ""
        writer.writerow(
            [
                _safe_cell(application.participant.username),
                _safe_cell(application.participant.email),
                application.applied_at.strftime("%Y-%m-%d"),
                consented,
            ]
        )
    return response


# only the researcher who owns the study can decide, and anything but accept or reject is ignored
@role_required("researcher", approved=True)
@require_POST
def application_decide(request, pk):
    application = get_object_or_404(Application, pk=pk, study__researcher=request.user)
    decision = request.POST.get("decision")
    if decision in ("accept", "reject"):
        try:
            decide_application(application, decision == "accept")
        except ApplicationError as error:
            messages.error(request, str(error))
        else:
            messages.success(
                request, "Application accepted." if decision == "accept" else "Application rejected."
            )
    return redirect("pages:study_applicants", pk=application.study.pk)


@role_required("researcher", approved=True)
def study_create(request):
    form = StudyForm(request.POST or None)
    if form.is_valid():
        study = form.save(commit=False)
        study.researcher = request.user
        study.save()
        messages.success(request, "Study saved.")
        return redirect("pages:researcher_studies")
    return render(request, "studies/study_form.html", {"form": form, "title": "New study"})


@role_required("researcher", approved=True)
def study_edit(request, pk):
    study = get_object_or_404(Study, pk=pk, researcher=request.user)
    form = StudyForm(request.POST or None, instance=study)
    if form.is_valid():
        form.save()
        messages.success(request, "Study updated.")
        return redirect("pages:researcher_studies")
    return render(request, "studies/study_form.html", {"form": form, "title": "Edit study"})
