from django.conf import settings
from django.contrib import messages


# While we develop, emails are printed in the terminal instead of being sent, so the site says so
def note_if_emails_are_printed(request):
    if settings.EMAIL_BACKEND.endswith("console.EmailBackend"):
        messages.info(
            request,
            "Demo mode: emails are printed in the terminal where the site runs. Nothing is sent to an inbox.",
        )
