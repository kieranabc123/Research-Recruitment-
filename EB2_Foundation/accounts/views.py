import logging

from django.contrib import messages
from django.contrib.auth import login, logout
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render
from django.utils import timezone

from studies.applications import participant_numbers, researcher_studies_with_counts

from .forms import DeleteAccountForm, ProfileForm, RegisterForm
from .notices import note_if_emails_are_printed
from .permissions import role_required

logger = logging.getLogger("accounts")


# Register: makes the account and logs the person straight in
def register(request):
    if request.user.is_authenticated:
        return redirect("accounts:dashboard")

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Your account is ready.")
        return redirect("accounts:dashboard")

    return render(request, "accounts/register.html", {"form": form})


# Forgot password: Django's page, plus the notice that emails are only printed while we develop
class ResetRequestView(auth_views.PasswordResetView):
    def form_valid(self, form):
        note_if_emails_are_printed(self.request)
        return super().form_valid(form)


# Dashboard: participants see their profile, approved researchers see their studies and the rest see their approval
@login_required
def dashboard(request):
    context = {}
    if request.user.role == "participant":
        context["profile"] = request.user.profile
        context.update(participant_numbers(request.user))
    elif request.user.is_researcher and request.user.approved:
        context["studies"] = researcher_studies_with_counts(request.user)
    return render(request, "accounts/dashboard.html", context)


# Edit profile (participants only): once every PROFILE_EDIT_COOLDOWN_MINUTES, until then
# the page only shows their answers and when they can edit again
@role_required("participant")
def profile_edit(request):
    profile = request.user.profile
    if not profile.can_edit_now:
        return render(request, "accounts/profile_form.html", {"profile": profile, "locked": True})

    form = ProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        profile = form.save(commit=False)
        profile.last_edited_at = timezone.now()
        profile.save()
        messages.success(request, "Profile saved.")
        return redirect("accounts:dashboard")

    return render(request, "accounts/profile_form.html", {"form": form, "profile": profile})


# Delete account (participants only): needs their password, then removes the account, the profile
# and the applications
@role_required("participant")
def delete_account(request):
    form = DeleteAccountForm(request.user, request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = request.user
        username = user.username
        logout(request)
        user.delete()
        logger.info("account deleted: %r", username)
        messages.success(request, "Your account and your data have been deleted.")
        return redirect("home")

    return render(request, "accounts/delete_account.html", {"form": form})
