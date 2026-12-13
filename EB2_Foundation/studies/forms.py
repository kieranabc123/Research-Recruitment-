from django import forms

from accounts.models import ParticipantProfile

from .models import Study


# the choices come from the participant profile, so the two always match
def _profile_choices(field_name):
    return ParticipantProfile._meta.get_field(field_name).choices


class StudyForm(forms.ModelForm):
    allowed_age_bands = forms.MultipleChoiceField(
        label="Age bands that can take part (leave empty for anyone)",
        choices=_profile_choices("age_band"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    allowed_education_levels = forms.MultipleChoiceField(
        label="Education levels that can take part (leave empty for anyone)",
        choices=_profile_choices("education_level"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    allowed_health_conditions = forms.MultipleChoiceField(
        label="Health answers that can take part (leave empty for anyone)",
        choices=_profile_choices("health_condition"),
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )

    class Meta:
        model = Study
        fields = [
            "title",
            "description",
            "time_commitment_minutes",
            "reward",
            "status",
            "category",
            "max_participants",
            "start_date",
            "end_date",
            "application_deadline",
            "consent_text",
            "allowed_age_bands",
            "allowed_education_levels",
            "allowed_health_conditions",
        ]
        widgets = {
            "time_commitment_minutes": forms.NumberInput(attrs={"min": 1}),
            "max_participants": forms.NumberInput(attrs={"min": 1}),
            "start_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "end_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "application_deadline": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
        }

    def clean_time_commitment_minutes(self):
        minutes = self.cleaned_data["time_commitment_minutes"]
        if minutes is not None and minutes < 1:
            raise forms.ValidationError("Enter at least 1 minute.")
        return minutes

    def clean_max_participants(self):
        places = self.cleaned_data.get("max_participants")
        if places is not None and places < 1:
            raise forms.ValidationError("Enter at least 1 place, or leave it empty for no limit.")
        return places

    def clean(self):
        cleaned = super().clean()
        start, end, deadline = (
            cleaned.get(name) for name in ("start_date", "end_date", "application_deadline")
        )
        if start and end and end < start:
            self.add_error("end_date", "The end date can't be before the start date.")
        if end and deadline and deadline > end:
            self.add_error("application_deadline", "The deadline can't be after the end date.")
        return cleaned
