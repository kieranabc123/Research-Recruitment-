from datetime import date, timedelta

from django.core import mail
from django.test import TestCase
from django.urls import reverse

from accounts.models import User

from .models import Application, Study
from .test_applications import PASSWORD, make_participant, make_researcher, make_study


def page(name, *args):
    return reverse(f"pages:{name}", args=args)


# What a participant sees
class ParticipantPageTests(TestCase):
    def setUp(self):
        self.researcher = make_researcher()
        self.participant = make_participant()
        self.client.force_login(self.participant)

    def test_list_shows_eligible_studies_only(self):
        make_study(self.researcher, title="Open to all")
        make_study(self.researcher, title="Over 65s only", allowed_age_bands=["65+"])
        make_study(self.researcher, title="Hidden draft", status=Study.Status.DRAFT)
        make_study(self.researcher, title="Too late", application_deadline=date.today() - timedelta(days=1))
        html = self.client.get(page("study_list")).content.decode()
        self.assertIn("Open to all", html)
        for hidden in ("Over 65s only", "Hidden draft", "Too late"):
            self.assertNotIn(hidden, html)

    def test_incomplete_profile_is_asked_to_finish(self):
        make_study(self.researcher, title="Open to all")
        self.client.force_login(make_participant("new", complete=False))
        html = self.client.get(page("study_list")).content.decode()
        self.assertIn("Complete your profile", html)
        self.assertNotIn("Open to all", html)

    def test_eligible_sees_apply_button(self):
        study = make_study(self.researcher)
        html = self.client.get(page("study_detail", study.pk)).content.decode()
        self.assertIn("Apply</button>", html)
        self.assertIn("consent", html)

    def test_not_eligible_sees_message(self):
        study = make_study(self.researcher, allowed_age_bands=["65+"])
        html = self.client.get(page("study_detail", study.pk)).content.decode()
        self.assertIn("do not meet the requirements", html)
        self.assertNotIn("Apply</button>", html)

    def test_draft_study_is_404(self):
        study = make_study(self.researcher, status=Study.Status.DRAFT)
        self.assertEqual(self.client.get(page("study_detail", study.pk)).status_code, 404)

    def test_apply_makes_pending_application(self):
        study = make_study(self.researcher)
        response = self.client.post(page("study_apply", study.pk), {"consent": "on"})
        self.assertRedirects(response, page("my_applications"))
        application = Application.objects.get()
        self.assertEqual((application.participant, application.status), (self.participant, "pending"))
        self.assertIn("Pending", self.client.get(page("my_applications")).content.decode())

    def test_apply_needs_consent(self):
        study = make_study(self.researcher)
        response = self.client.post(page("study_apply", study.pk), follow=True)
        self.assertEqual(Application.objects.count(), 0)
        self.assertIn("Tick the consent box", response.content.decode())

    def test_apply_rejects_get(self):
        study = make_study(self.researcher)
        self.assertEqual(self.client.get(page("study_apply", study.pk)).status_code, 405)

    def test_withdraw(self):
        study = make_study(self.researcher)
        application = Application.objects.create(participant=self.participant, study=study)
        self.client.post(page("application_withdraw", application.pk))
        application.refresh_from_db()
        self.assertEqual(application.status, "withdrawn")

    def test_cannot_withdraw_someone_elses(self):
        study = make_study(self.researcher)
        theirs = Application.objects.create(participant=make_participant("other"), study=study)
        self.assertEqual(self.client.post(page("application_withdraw", theirs.pk)).status_code, 404)
        theirs.refresh_from_db()
        self.assertEqual(theirs.status, "pending")

    def test_study_page_shows_spaces_left(self):
        study = make_study(self.researcher, max_participants=3)
        Application.objects.create(participant=make_participant("other"), study=study, status="accepted")
        html = self.client.get(page("study_detail", study.pk)).content.decode()
        self.assertIn("Spaces left:</strong> 2", html)

    def test_no_spaces_line_without_a_limit(self):
        study = make_study(self.researcher)
        self.assertNotIn("Spaces left", self.client.get(page("study_detail", study.pk)).content.decode())

    def test_researcher_pages_are_closed(self):
        for name in ("researcher_studies", "study_create"):
            self.assertEqual(self.client.get(page(name)).status_code, 403)


# What a researcher sees
class ResearcherPageTests(TestCase):
    def setUp(self):
        self.researcher = make_researcher()
        self.study = make_study(self.researcher)
        self.application = Application.objects.create(participant=make_participant(), study=self.study)
        self.client.force_login(self.researcher)

    def test_pages_load(self):
        for url in (
            page("researcher_studies"),
            page("study_create"),
            page("study_edit", self.study.pk),
            page("study_applicants", self.study.pk),
        ):
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_accept(self):
        self.client.post(page("application_decide", self.application.pk), {"decision": "accept"})
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "accepted")
        self.assertEqual(len(mail.outbox), 1)

    def test_reject(self):
        self.client.post(page("application_decide", self.application.pk), {"decision": "reject"})
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "rejected")

    def test_unknown_decision_is_ignored(self):
        self.client.post(page("application_decide", self.application.pk), {"decision": "maybe"})
        self.application.refresh_from_db()
        self.assertEqual(self.application.status, "pending")

    def test_create_study(self):
        data = {
            "title": "New study",
            "description": "Text",
            "time_commitment_minutes": 15,
            "status": "open",
            "allowed_age_bands": ["18-24"],
        }
        self.client.post(page("study_create"), data)
        study = Study.objects.get(title="New study")
        self.assertEqual(study.researcher, self.researcher)
        self.assertEqual(study.allowed_age_bands, ["18-24"])

    def test_other_researcher_gets_404(self):
        self.client.force_login(make_researcher("other"))
        self.assertEqual(self.client.get(page("study_applicants", self.study.pk)).status_code, 404)
        self.assertEqual(self.client.get(page("study_edit", self.study.pk)).status_code, 404)
        self.assertEqual(
            self.client.post(
                page("application_decide", self.application.pk), {"decision": "accept"}
            ).status_code,
            404,
        )

    def test_table_shows_accepted_against_the_limit(self):
        self.study.max_participants = 2
        self.study.save()
        self.application.status = "accepted"
        self.application.save()
        html = self.client.get(page("researcher_studies")).content.decode()
        self.assertIn("1 of 2", html)

    def test_export_has_the_accepted_participants_only(self):
        self.application.status = "accepted"
        self.application.save()
        Application.objects.create(participant=make_participant("waiting"), study=self.study)
        response = self.client.get(page("study_export", self.study.pk))
        self.assertEqual(response["Content-Type"], "text/csv")
        self.assertIn("attachment", response["Content-Disposition"])
        text = response.content.decode()
        self.assertIn("pat@example.com", text)
        self.assertNotIn("waiting", text)

    def test_export_cells_cannot_run_as_formulas(self):
        Application.objects.create(participant=make_participant("+evil"), study=self.study, status="accepted")
        text = self.client.get(page("study_export", self.study.pk)).content.decode()
        self.assertIn("'+evil", text)

    def test_other_researcher_cannot_export(self):
        self.client.force_login(make_researcher("other"))
        self.assertEqual(self.client.get(page("study_export", self.study.pk)).status_code, 404)

    def test_participant_cannot_export(self):
        self.client.force_login(make_participant("someone"))
        self.assertEqual(self.client.get(page("study_export", self.study.pk)).status_code, 403)

    def test_unapproved_researcher_gets_403(self):
        waiting = User.objects.create_user("waiting", "w@example.com", PASSWORD, role="researcher")
        self.client.force_login(waiting)
        self.assertEqual(self.client.get(page("researcher_studies")).status_code, 403)


# The whole journey in one run: sign up, profile, study, apply, accept
class WholeJourneyTest(TestCase):
    def test_whole_journey(self):
        researcher_client, participant_client = self.client_class(), self.client_class()
        make_researcher()
        researcher_client.login(username="res", password=PASSWORD)

        # a participant signs up and fills in their profile
        sign_up = {
            "username": "journey",
            "email": "journey@example.com",
            "role": "participant",
            "password1": "a-Good-pass-123",
            "password2": "a-Good-pass-123",
            "accept_terms": "on",
        }
        participant_client.post(reverse("accounts:register"), sign_up)
        participant_client.post(
            reverse("accounts:profile"),
            {"age_band": "25-34", "education_level": "postgraduate", "health_condition": "prefer_not"},
        )

        # the researcher publishes a study
        researcher_client.post(
            page("study_create"),
            {
                "title": "Journey study",
                "description": "Text",
                "time_commitment_minutes": 20,
                "status": "open",
                "consent_text": "You agree to take part.",
                "allowed_age_bands": ["25-34"],
            },
        )
        study = Study.objects.get(title="Journey study")

        # the participant finds it because the matching says they qualify
        self.assertIn("Journey study", participant_client.get(page("study_list")).content.decode())

        # they apply with consent and the researcher accepts
        participant_client.post(page("study_apply", study.pk), {"consent": "on"})
        application = Application.objects.get()
        self.assertIsNotNone(application.consented_at)
        self.assertIn("journey", researcher_client.get(page("study_applicants", study.pk)).content.decode())
        researcher_client.post(page("application_decide", application.pk), {"decision": "accept"})

        # and the participant sees the result
        self.assertIn("Accepted", participant_client.get(page("my_applications")).content.decode())
