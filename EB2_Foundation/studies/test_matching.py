from datetime import date, timedelta

from django.test import SimpleTestCase, TestCase

from accounts.models import ParticipantProfile

from .matching import check_eligibility, eligible_studies, study_reasons
from .models import Study
from .test_applications import make_participant, make_researcher, make_study


# A study for people aged 25-64 with no health condition (values match the choices on the models)
def study(**changes):
    data = {
        "status": "open",
        "application_deadline": date.today() + timedelta(days=30),
        "allowed_age_bands": ["25-34", "35-44", "45-54", "55-64"],
        "allowed_health_conditions": ["no"],
        "allowed_education_levels": ["college", "undergraduate", "postgraduate"],
    }
    return Study(**{**data, **changes})


# A participant who passes everything on that study
def person(**changes):
    data = {"age_band": "35-44", "health_condition": "no", "education_level": "undergraduate"}
    return ParticipantProfile(**{**data, **changes})


# empty lists mean anyone can take part
open_to_all = {"allowed_age_bands": [], "allowed_health_conditions": [], "allowed_education_levels": []}


# Eligibility
class EligibilityTests(SimpleTestCase):
    def test_eligible(self):
        self.assertEqual(check_eligibility(person(), study()), (True, []))

    def test_too_young(self):
        self.assertEqual(check_eligibility(person(age_band="18-24"), study()), (False, ["age_band"]))

    def test_too_old(self):
        self.assertEqual(check_eligibility(person(age_band="65+"), study()), (False, ["age_band"]))

    def test_health_not_accepted(self):
        self.assertEqual(
            check_eligibility(person(health_condition="yes"), study()), (False, ["health_condition"])
        )

    def test_health_accepted(self):
        accepting = study(allowed_health_conditions=["yes", "no"])
        self.assertEqual(check_eligibility(person(health_condition="yes"), accepting), (True, []))

    def test_prefer_not_to_say_does_not_match(self):
        result = check_eligibility(person(health_condition="prefer_not"), study())
        self.assertEqual(result, (False, ["health_condition"]))

    def test_education_not_accepted(self):
        self.assertEqual(
            check_eligibility(person(education_level="secondary"), study()), (False, ["education_level"])
        )

    def test_two_failures_are_both_listed(self):
        result = check_eligibility(person(age_band="18-24", education_level="secondary"), study())
        self.assertEqual(result, (False, ["age_band", "education_level"]))

    def test_empty_lists_mean_anyone(self):
        result = check_eligibility(
            person(age_band="18-24", education_level="secondary"), study(**open_to_all)
        )
        self.assertEqual(result, (True, []))


# Is the study taking applications?
class StudyReasonsTests(SimpleTestCase):
    def test_open(self):
        self.assertEqual(study_reasons(study()), (True, []))

    def test_draft(self):
        self.assertEqual(study_reasons(study(status="draft")), (False, ["status"]))

    def test_closed(self):
        self.assertEqual(study_reasons(study(status="closed")), (False, ["status"]))

    def test_past_deadline(self):
        result = study_reasons(study(application_deadline=date(2025, 1, 1)))
        self.assertEqual(result, (False, ["application_deadline"]))

    def test_deadline_today_is_still_open(self):
        self.assertEqual(study_reasons(study(application_deadline=date.today())), (True, []))

    def test_no_deadline(self):
        self.assertEqual(study_reasons(study(application_deadline=None)), (True, []))


# The list of studies a participant can take part in
class EligibleStudiesTests(TestCase):
    def test_only_open_in_date_matching_studies_are_listed(self):
        researcher = make_researcher()
        profile = make_participant().profile
        match = make_study(researcher, title="Match", allowed_age_bands=["18-24"])
        make_study(researcher, title="Wrong age", allowed_age_bands=["65+"])
        make_study(researcher, title="Draft", status="draft")
        make_study(researcher, title="Closed", status="closed")
        make_study(researcher, title="Too late", application_deadline=date.today() - timedelta(days=1))
        self.assertEqual(eligible_studies(profile), [match])
