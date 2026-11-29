from datetime import date

from .models import Study

# which profile field is checked against which list on the study (failures are listed in this order)
CRITERIA = [
    ("age_band", "allowed_age_bands"),
    ("health_condition", "allowed_health_conditions"),
    ("education_level", "allowed_education_levels"),
]


# Study open check: returns (is_open, reasons). A draft or closed study and a past deadline all fail it.
def study_reasons(study):
    reasons = []

    if study.application_deadline and study.application_deadline < date.today():
        reasons.append("application_deadline")
    if study.status != "open":
        reasons.append("status")
    is_open = len(reasons) == 0
    return is_open, reasons


# Eligibility: returns (eligible, failed). An empty list on the study means anyone can take part.
def check_eligibility(participant, study):
    failed = []

    for profile_field, study_field in CRITERIA:
        allowed = getattr(study, study_field)
        if allowed and getattr(participant, profile_field) not in allowed:
            failed.append(profile_field)

    eligible = len(failed) == 0
    return eligible, failed


# The open studies this participant can take part in, for the study list
def eligible_studies(participant):
    studies = Study.objects.filter(status=Study.Status.OPEN)
    return [s for s in studies if study_reasons(s)[0] and check_eligibility(participant, s)[0]]
