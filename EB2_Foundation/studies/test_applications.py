from datetime import date, timedelta

from django.core import mail
from django.test import TestCase

from accounts.models import User

from .applications import (
    ApplicationError,
    apply_to_study,
    decide_application,
    spaces_left,
    study_is_full,
    withdraw_application,
)
from .models import Application, Study

PASSWORD = "x-Good-pass-1"


# Small helpers, also used by test_pages.py
def make_researcher(name="res"):
    return User.objects.create_user(name, f"{name}@example.com", PASSWORD, role="researcher", approved=True)


def make_participant(name="pat", age="18-24", education="undergraduate", health="no", complete=True):
    user = User.objects.create_user(name, f"{name}@example.com", PASSWORD)
    if complete:
        user.profile.age_band = age
        user.profile.education_level = education
        user.profile.health_condition = health
        user.profile.save()
    return user


def make_study(researcher, **changes):
    data = {
        "researcher": researcher,
        "title": "A study",
        "description": "Some text",
        "time_commitment_minutes": 10,
        "status": Study.Status.OPEN,
        "consent_text": "You agree to take part.",
    }
    return Study.objects.create(**{**data, **changes})


# Applying
class ApplyTests(TestCase):
    def setUp(self):
        self.researcher = make_researcher()
        self.participant = make_participant()
        self.study = make_study(self.researcher)

    def test_valid_application_is_pending_with_consent(self):
        application = apply_to_study(self.participant, self.study, consent_given=True)
        self.assertEqual(application.status, Application.Status.PENDING)
        self.assertIsNotNone(application.consented_at)

    def test_consent_must_be_ticked(self):
        with self.assertRaisesMessage(ApplicationError, "Tick the consent box"):
            apply_to_study(self.participant, self.study, consent_given=False)
        self.assertEqual(Application.objects.count(), 0)

    def test_no_consent_form_means_no_tick(self):
        study = make_study(self.researcher, title="No form", consent_text="")
        application = apply_to_study(self.participant, study, consent_given=False)
        self.assertIsNone(application.consented_at)

    def test_incomplete_profile(self):
        newcomer = make_participant("new", complete=False)
        with self.assertRaisesMessage(ApplicationError, "Complete your profile"):
            apply_to_study(newcomer, self.study, consent_given=True)

    def test_not_eligible(self):
        study = make_study(self.researcher, title="Over 65s", allowed_age_bands=["65+"])
        with self.assertRaisesMessage(ApplicationError, "do not meet the requirements"):
            apply_to_study(self.participant, study, consent_given=True)

    def test_draft_study(self):
        study = make_study(self.researcher, title="Draft", status=Study.Status.DRAFT)
        with self.assertRaisesMessage(ApplicationError, "not taking applications"):
            apply_to_study(self.participant, study, consent_given=True)

    def test_past_deadline(self):
        study = make_study(
            self.researcher, title="Late", application_deadline=date.today() - timedelta(days=1)
        )
        with self.assertRaisesMessage(ApplicationError, "not taking applications"):
            apply_to_study(self.participant, study, consent_given=True)

    def test_deadline_day_is_allowed(self):
        study = make_study(self.researcher, title="Last day", application_deadline=date.today())
        self.assertIsNotNone(apply_to_study(self.participant, study, consent_given=True))

    def test_full_study(self):
        study = make_study(self.researcher, title="Full", max_participants=1)
        Application.objects.create(participant=make_participant("other"), study=study, status="accepted")
        self.assertTrue(study_is_full(study))
        with self.assertRaisesMessage(ApplicationError, "full"):
            apply_to_study(self.participant, study, consent_given=True)

    def test_pending_does_not_fill_a_study(self):
        study = make_study(self.researcher, title="One place", max_participants=1)
        Application.objects.create(participant=make_participant("other"), study=study, status="pending")
        self.assertFalse(study_is_full(study))

    def test_cannot_apply_twice(self):
        apply_to_study(self.participant, self.study, consent_given=True)
        with self.assertRaisesMessage(ApplicationError, "already applied"):
            apply_to_study(self.participant, self.study, consent_given=True)
        self.assertEqual(Application.objects.count(), 1)

    def test_apply_again_after_withdrawing(self):
        application = apply_to_study(self.participant, self.study, consent_given=True)
        withdraw_application(application)
        again = apply_to_study(self.participant, self.study, consent_given=True)
        self.assertEqual(again.pk, application.pk)
        self.assertEqual(again.status, Application.Status.PENDING)

    def test_application_is_logged(self):
        with self.assertLogs("studies", level="INFO") as logs:
            apply_to_study(self.participant, self.study, consent_given=True)
        self.assertIn("application made: 'pat'", logs.output[0])


# Accepting, rejecting and withdrawing
class DecisionTests(TestCase):
    def setUp(self):
        self.researcher = make_researcher()
        self.study = make_study(self.researcher)
        self.application = apply_to_study(make_participant(), self.study, consent_given=True)

    def test_accept(self):
        decide_application(self.application, accept=True)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, Application.Status.ACCEPTED)

    def test_reject(self):
        decide_application(self.application, accept=False)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, Application.Status.REJECTED)

    def test_cannot_decide_twice(self):
        decide_application(self.application, accept=True)
        with self.assertRaisesMessage(ApplicationError, "already been decided"):
            decide_application(self.application, accept=False)

    def test_full_study_cannot_accept(self):
        self.study.max_participants = 1
        self.study.save()
        Application.objects.create(participant=make_participant("other"), study=self.study, status="accepted")
        with self.assertRaisesMessage(ApplicationError, "full"):
            decide_application(self.application, accept=True)

    def test_withdraw_pending(self):
        withdraw_application(self.application)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, Application.Status.WITHDRAWN)

    def test_withdraw_accepted(self):
        decide_application(self.application, accept=True)
        withdraw_application(self.application)
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, Application.Status.WITHDRAWN)

    def test_cannot_withdraw_rejected(self):
        decide_application(self.application, accept=False)
        with self.assertRaisesMessage(ApplicationError, "cannot be withdrawn"):
            withdraw_application(self.application)

    def test_decision_is_logged(self):
        with self.assertLogs("studies", level="INFO") as logs:
            decide_application(self.application, accept=True)
        self.assertIn("application accepted: 'pat'", logs.output[0])

    def test_accept_emails_the_participant(self):
        decide_application(self.application, accept=True)
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ["pat@example.com"])
        self.assertIn("accepted", mail.outbox[0].subject)

    def test_reject_emails_the_participant(self):
        decide_application(self.application, accept=False)
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("rejected", mail.outbox[0].subject)

    def test_no_email_when_the_decision_fails(self):
        decide_application(self.application, accept=True)
        mail.outbox.clear()
        with self.assertRaises(ApplicationError):
            decide_application(self.application, accept=False)
        self.assertEqual(len(mail.outbox), 0)


# Places left in a study
class SpacesLeftTests(TestCase):
    def setUp(self):
        self.researcher = make_researcher()

    def test_only_accepted_applications_use_a_place(self):
        study = make_study(self.researcher, max_participants=3)
        Application.objects.create(participant=make_participant("a"), study=study, status="accepted")
        Application.objects.create(participant=make_participant("b"), study=study, status="pending")
        self.assertEqual(spaces_left(study), 2)

    def test_no_limit(self):
        self.assertIsNone(spaces_left(make_study(self.researcher)))

    def test_never_below_zero(self):
        study = make_study(self.researcher, max_participants=1)
        Application.objects.create(participant=make_participant("a"), study=study, status="accepted")
        Application.objects.create(participant=make_participant("b"), study=study, status="accepted")
        self.assertEqual(spaces_left(study), 0)
