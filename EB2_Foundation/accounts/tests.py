import re
from contextlib import redirect_stdout
from datetime import timedelta
from io import StringIO

from django.conf import settings
from django.contrib.admin.models import LogEntry
from django.contrib.auth.models import AnonymousUser
from django.core import mail
from django.core.cache import cache
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from .forms import ProfileForm
from .models import ParticipantProfile, User
from .permissions import role_required
from studies.models import Application, Study

PASSWORD = "a-Good-pass-123"
CONSOLE = "django.core.mail.backends.console.EmailBackend"

REGISTER_DATA = {
    "username": "newperson",
    "email": "new@example.com",
    "role": "participant",
    "password1": PASSWORD,
    "password2": PASSWORD,
    "accept_terms": "on",
}


# Signing up
class RegisterTests(TestCase):
    def test_participant_is_approved_and_gets_a_profile(self):
        self.client.post(reverse("accounts:register"), REGISTER_DATA)
        user = User.objects.get(username="newperson")
        self.assertEqual(user.role, "participant")
        self.assertTrue(user.approved)
        self.assertTrue(ParticipantProfile.objects.filter(user=user).exists())

    def test_researcher_starts_unapproved(self):
        self.client.post(reverse("accounts:register"), {**REGISTER_DATA, "role": "researcher"})
        user = User.objects.get(username="newperson")
        self.assertTrue(user.is_researcher)
        self.assertFalse(user.approved)

    def test_nobody_can_register_as_admin(self):
        response = self.client.post(reverse("accounts:register"), {**REGISTER_DATA, "role": "admin"})
        self.assertEqual(response.status_code, 200)  # the form comes back with an error
        self.assertFalse(User.objects.filter(username="newperson").exists())

    def test_terms_must_be_accepted(self):
        data = {k: v for k, v in REGISTER_DATA.items() if k != "accept_terms"}
        self.client.post(reverse("accounts:register"), data)
        self.assertFalse(User.objects.filter(username="newperson").exists())

    def test_the_time_the_terms_were_accepted_is_saved(self):
        self.client.post(reverse("accounts:register"), REGISTER_DATA)
        self.assertIsNotNone(User.objects.get(username="newperson").terms_accepted_at)

    def test_an_email_can_only_be_used_once(self):
        User.objects.create_user("first", "Used@Example.com", PASSWORD)
        response = self.client.post(
            reverse("accounts:register"), {**REGISTER_DATA, "email": "used@example.com"}
        )
        self.assertEqual(response.status_code, 200)
        self.assertFalse(User.objects.filter(username="newperson").exists())

    def test_superuser_is_an_approved_admin(self):
        user = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        self.assertEqual(user.role, "admin")
        self.assertTrue(user.approved)


# Every participant gets a profile
class ProfileCreationTests(TestCase):
    def test_participant_made_outside_the_form_gets_a_profile(self):
        user = User.objects.create_user("viaadmin", "a@example.com", PASSWORD)
        self.assertTrue(ParticipantProfile.objects.filter(user=user).exists())
        self.assertEqual(user.profile.age_band, "")

    def test_researchers_and_admins_get_no_profile(self):
        researcher = User.objects.create_user("res", "r@example.com", PASSWORD, role="researcher")
        admin = User.objects.create_superuser("boss", "b@example.com", PASSWORD)
        self.assertFalse(ParticipantProfile.objects.filter(user__in=[researcher, admin]).exists())

    def test_saving_twice_keeps_one_profile(self):
        user = User.objects.create_user("pat", "p@example.com", PASSWORD)
        user.save()
        self.assertEqual(ParticipantProfile.objects.filter(user=user).count(), 1)


# Admin approving researchers
class ApprovalTests(TestCase):
    def test_admin_can_approve_a_researcher(self):
        admin = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        researcher = User.objects.create_user("res", "res@example.com", PASSWORD, role="researcher")
        self.assertFalse(researcher.approved)

        self.client.force_login(admin)
        self.client.post(
            reverse("admin:accounts_user_changelist"),
            {"action": "approve_researchers", "_selected_action": [researcher.pk]},
        )
        researcher.refresh_from_db()
        self.assertTrue(researcher.approved)

    def test_admin_can_reject_a_researcher_and_they_are_emailed(self):
        admin = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        researcher = User.objects.create_user(
            "res", "res@example.com", PASSWORD, role="researcher", approved=True
        )
        self.client.force_login(admin)
        self.client.post(
            reverse("admin:accounts_user_changelist"),
            {"action": "reject_researchers", "_selected_action": [researcher.pk]},
        )
        researcher.refresh_from_db()
        self.assertFalse(researcher.approved)
        self.assertTrue(researcher.rejected)
        self.assertEqual([m.to for m in mail.outbox], [["res@example.com"]])
        self.assertIn("rejected", mail.outbox[0].subject)

    @override_settings(EMAIL_BACKEND=CONSOLE)
    def test_approving_says_the_email_is_printed(self):
        admin = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        researcher = User.objects.create_user("res", "res@example.com", PASSWORD, role="researcher")
        self.client.force_login(admin)
        data = {"action": "approve_researchers", "_selected_action": [researcher.pk]}
        with redirect_stdout(StringIO()):
            response = self.client.post(reverse("admin:accounts_user_changelist"), data, follow=True)
        self.assertContains(response, "Demo mode")

    def test_approving_clears_a_rejection_and_emails_the_researcher(self):
        admin = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        researcher = User.objects.create_user(
            "res", "res@example.com", PASSWORD, role="researcher", rejected=True
        )
        self.client.force_login(admin)
        self.client.post(
            reverse("admin:accounts_user_changelist"),
            {"action": "approve_researchers", "_selected_action": [researcher.pk]},
        )
        researcher.refresh_from_db()
        self.assertTrue(researcher.approved)
        self.assertFalse(researcher.rejected)
        self.assertIn("approved", mail.outbox[0].subject)

    def test_approving_leaves_participants_alone(self):
        admin = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        participant = User.objects.create_user("pat", "pat@example.com", PASSWORD)
        self.client.force_login(admin)
        self.client.post(
            reverse("admin:accounts_user_changelist"),
            {"action": "approve_researchers", "_selected_action": [participant.pk]},
        )
        participant.refresh_from_db()
        self.assertEqual(participant.role, "participant")

    def test_participant_cannot_use_the_admin_site(self):
        participant = User.objects.create_user("pat", "pat@example.com", PASSWORD)
        self.client.force_login(participant)
        response = self.client.get(reverse("admin:index"))
        self.assertEqual(response.status_code, 302)  # sent to the admin login


# The @role_required check
class RoleRequiredTests(TestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.participant = User.objects.create_user("pat", "p@example.com", PASSWORD)
        self.approved = User.objects.create_user(
            "ra", "ra@example.com", PASSWORD, role="researcher", approved=True
        )
        self.unapproved = User.objects.create_user("ru", "ru@example.com", PASSWORD, role="researcher")

        @role_required("participant")
        def participants_only(request):
            return "ok"

        @role_required("researcher", approved=True)
        def approved_researchers_only(request):
            return "ok"

        self.participants_only = participants_only
        self.approved_researchers_only = approved_researchers_only

    def request_as(self, user):
        request = self.factory.get("/anything/")
        request.user = user
        return request

    def test_right_role_gets_through(self):
        self.assertEqual(self.participants_only(self.request_as(self.participant)), "ok")
        self.assertEqual(self.approved_researchers_only(self.request_as(self.approved)), "ok")

    def test_wrong_role_is_blocked(self):
        with self.assertRaises(PermissionDenied):
            self.participants_only(self.request_as(self.approved))
        with self.assertRaises(PermissionDenied):
            self.approved_researchers_only(self.request_as(self.participant))

    def test_unapproved_researcher_is_blocked(self):
        with self.assertRaises(PermissionDenied):
            self.approved_researchers_only(self.request_as(self.unapproved))

    def test_logged_out_person_goes_to_login(self):
        response = self.participants_only(self.request_as(AnonymousUser()))
        self.assertEqual(response.status_code, 302)


# The pages
class PageTests(TestCase):
    def test_home_page_loads(self):
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)

    def test_home_page_has_login_and_sign_up(self):
        html = self.client.get(reverse("home")).content.decode()
        self.assertIn(reverse("accounts:login"), html)
        self.assertIn(reverse("accounts:register"), html)

    def test_home_page_sends_a_logged_in_person_to_the_dashboard(self):
        self.client.force_login(User.objects.create_user("pat", "pat@example.com", PASSWORD))
        self.assertIn(reverse("accounts:dashboard"), self.client.get(reverse("home")).content.decode())

    def test_a_wrong_password_shows_a_red_alert(self):
        User.objects.create_user("pat", "pat@example.com", PASSWORD)
        response = self.client.post(reverse("accounts:login"), {"username": "pat", "password": "nope"})
        self.assertContains(response, 'class="alert alert-danger"')

    def test_pages_have_a_skip_link_and_a_main_area(self):
        for name in ("home", "accounts:login", "terms"):
            html = self.client.get(reverse(name)).content.decode()
            self.assertIn('href="#main"', html)
            self.assertIn('id="main"', html)

    def test_buttons_say_log_in_and_sign_up(self):
        home = self.client.get(reverse("home")).content.decode()
        self.assertIn(">Log in</a>", home)
        self.assertIn(">Sign up</a>", home)
        login = self.client.get(reverse("accounts:login")).content.decode()
        self.assertIn(">Log in</button>", login)
        self.assertIn(">Sign up</a>", login)
        self.assertNotIn(">Login<", home + login)

    def test_profile_percent_complete(self):
        profile = User.objects.create_user("pat", "pat@example.com", PASSWORD).profile
        self.assertEqual(profile.percent_complete, 0)
        profile.age_band = "18-24"
        self.assertEqual(profile.percent_complete, 33)
        profile.education_level = "undergraduate"
        self.assertEqual(profile.percent_complete, 67)
        profile.health_condition = "no"
        self.assertEqual(profile.percent_complete, 100)

    def test_profile_form_only_asks_for_the_bands(self):
        fields = ["age_band", "education_level", "health_condition", "sensitive_consent"]
        self.assertEqual(list(ProfileForm().fields), fields)

    def test_dashboard_needs_login(self):
        response = self.client.get(reverse("accounts:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("accounts:login"), response.url)

    def test_participant_sees_the_dashboard(self):
        user = User.objects.create_user("pat", "p@example.com", PASSWORD)
        self.client.force_login(user)
        self.assertEqual(self.client.get(reverse("accounts:dashboard")).status_code, 200)

    def test_login_works(self):
        User.objects.create_user("pat", "p@example.com", PASSWORD)
        response = self.client.post(reverse("accounts:login"), {"username": "pat", "password": PASSWORD})
        self.assertRedirects(response, reverse("accounts:dashboard"))


# Forgot password and change password
class PasswordTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("pat", "pat@example.com", PASSWORD)

    def test_reset_link_lets_you_choose_a_new_password(self):
        self.client.post(
            reverse("accounts:password_reset"),
            {"email": "pat@example.com", "confirm_email": "pat@example.com"},
        )
        self.assertEqual(len(mail.outbox), 1)

        link = re.search(r"http://testserver(\S+)", mail.outbox[0].body).group(1)
        response = self.client.get(link, follow=True)  # Django swaps the link for a form address
        new_password = "another-Good-pass-9"
        self.client.post(
            response.redirect_chain[-1][0], {"new_password1": new_password, "new_password2": new_password}
        )

        self.assertTrue(self.client.login(username="pat", password=new_password))

    def test_unknown_email_sends_nothing_and_says_nothing(self):
        data = {"email": "nobody@example.com", "confirm_email": "nobody@example.com"}
        response = self.client.post(reverse("accounts:password_reset"), data)
        self.assertRedirects(response, reverse("accounts:password_reset_done"))
        self.assertEqual(len(mail.outbox), 0)

    @override_settings(EMAIL_BACKEND=CONSOLE)
    def test_reset_page_says_emails_are_printed_while_we_develop(self):
        data = {"email": "pat@example.com", "confirm_email": "pat@example.com"}
        with redirect_stdout(StringIO()):
            response = self.client.post(reverse("accounts:password_reset"), data, follow=True)
        self.assertContains(response, "Demo mode")

    def test_reset_page_has_no_demo_notice_when_emails_are_really_sent(self):
        data = {"email": "pat@example.com", "confirm_email": "pat@example.com"}
        response = self.client.post(reverse("accounts:password_reset"), data, follow=True)
        self.assertNotContains(response, "Demo mode")

    def test_reset_needs_the_same_email_twice(self):
        data = {"email": "pat@example.com", "confirm_email": "other@example.com"}
        response = self.client.post(reverse("accounts:password_reset"), data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(len(mail.outbox), 0)

    def test_logged_in_user_can_change_their_password(self):
        self.client.force_login(self.user)
        new_password = "another-Good-pass-9"
        self.client.post(
            reverse("accounts:password_change"),
            {"old_password": PASSWORD, "new_password1": new_password, "new_password2": new_password},
        )
        self.assertTrue(self.client.login(username="pat", password=new_password))

    def test_change_password_needs_login(self):
        response = self.client.get(reverse("accounts:password_change"))
        self.assertEqual(response.status_code, 302)

    def test_change_password_page_asks_for_the_passwords(self):
        self.client.force_login(self.user)
        html = self.client.get(reverse("accounts:password_change")).content.decode()
        for name in ("old_password", "new_password1", "new_password2"):
            self.assertIn(f'name="{name}"', html)
        self.assertNotIn("confirm_email", html)


# The activity log
class ActivityLogTests(TestCase):
    def test_login_is_logged(self):
        User.objects.create_user("pat", "pat@example.com", PASSWORD)
        with self.assertLogs("accounts", level="INFO") as logs:
            self.client.post(reverse("accounts:login"), {"username": "pat", "password": PASSWORD})
        self.assertIn("login: 'pat'", logs.output[0])

    def test_failed_login_is_logged_without_the_password(self):
        User.objects.create_user("pat", "pat@example.com", PASSWORD)
        with self.assertLogs("accounts", level="WARNING") as logs:
            self.client.post(reverse("accounts:login"), {"username": "pat", "password": "wrong-pass-1"})
        self.assertIn("failed login for username 'pat'", logs.output[0])
        self.assertNotIn("wrong-pass-1", logs.output[0])

    def test_approval_is_logged_and_added_to_the_admin_history(self):
        admin = User.objects.create_superuser("boss", "boss@example.com", PASSWORD)
        researcher = User.objects.create_user("res", "res@example.com", PASSWORD, role="researcher")
        self.client.force_login(admin)
        with self.assertLogs("accounts", level="INFO") as logs:
            self.client.post(
                reverse("admin:accounts_user_changelist"),
                {"action": "approve_researchers", "_selected_action": [researcher.pk]},
            )
        self.assertTrue(any("researcher approved: 'res' by 'boss'" in line for line in logs.output))
        self.assertTrue(
            LogEntry.objects.filter(
                object_id=str(researcher.pk), change_message="Researcher approved"
            ).exists()
        )


# Profile form and page
class ProfileTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("pat", "p@example.com", PASSWORD)
        self.profile = self.user.profile
        self.answers = {"age_band": "18-24", "education_level": "college", "health_condition": "prefer_not"}

    def test_health_answer_needs_consent(self):
        form = ProfileForm({**self.answers, "health_condition": "yes"}, instance=self.profile)
        self.assertFalse(form.is_valid())
        self.assertIn("sensitive_consent", form.errors)

    def test_health_answer_with_consent_saves_the_time(self):
        data = {**self.answers, "health_condition": "yes", "sensitive_consent": "on"}
        form = ProfileForm(data, instance=self.profile)
        self.assertTrue(form.is_valid())
        self.assertIsNotNone(form.save().sensitive_consent_at)

    def test_prefer_not_to_say_needs_no_consent(self):
        form = ProfileForm(self.answers, instance=self.profile)
        self.assertTrue(form.is_valid())
        self.assertIsNone(form.save().sensitive_consent_at)

    def test_every_answer_is_required(self):
        form = ProfileForm({"age_band": "18-24"}, instance=self.profile)
        self.assertFalse(form.is_valid())

    def test_participant_can_save_their_profile(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse("accounts:profile"), self.answers)
        self.assertRedirects(response, reverse("accounts:dashboard"))
        self.profile.refresh_from_db()
        self.assertTrue(self.profile.is_complete)
        self.assertIsNotNone(self.profile.last_edited_at)

    def test_second_edit_inside_the_cooldown_is_ignored(self):
        self.client.force_login(self.user)
        self.client.post(reverse("accounts:profile"), self.answers)
        response = self.client.post(reverse("accounts:profile"), {**self.answers, "age_band": "65+"})
        self.assertEqual(response.status_code, 200)  # the locked page, not a redirect
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.age_band, "18-24")

    def test_edit_is_allowed_again_after_the_cooldown(self):
        self.client.force_login(self.user)
        self.client.post(reverse("accounts:profile"), self.answers)
        self.profile.refresh_from_db()
        self.profile.last_edited_at = timezone.now() - timedelta(minutes=11)
        self.profile.save()
        self.client.post(reverse("accounts:profile"), {**self.answers, "age_band": "65+"})
        self.profile.refresh_from_db()
        self.assertEqual(self.profile.age_band, "65+")

    def test_first_edit_is_never_blocked(self):
        self.assertIsNone(self.profile.next_edit_at)
        self.assertTrue(self.profile.can_edit_now)

    def test_researcher_cannot_open_the_profile_page(self):
        researcher = User.objects.create_user(
            "ra", "ra@example.com", PASSWORD, role="researcher", approved=True
        )
        self.client.force_login(researcher)
        self.assertEqual(self.client.get(reverse("accounts:profile")).status_code, 403)


# Rejected researchers
class RejectionDashboardTests(TestCase):
    def dashboard_for(self, **flags):
        researcher = User.objects.create_user("res", "res@example.com", PASSWORD, role="researcher", **flags)
        self.client.force_login(researcher)
        return self.client.get(reverse("accounts:dashboard")).content.decode()

    def test_rejected_researcher_is_told(self):
        self.assertIn("Your account was not approved.", self.dashboard_for(rejected=True))

    def test_waiting_researcher_is_told_to_wait(self):
        self.assertIn("waiting for admin approval", self.dashboard_for())

    def test_approved_researcher_is_told(self):
        self.assertIn("Status</span> Approved", self.dashboard_for(approved=True))


# Too many wrong passwords
class LoginLimitTests(TestCase):
    def setUp(self):
        cache.clear()
        User.objects.create_user("locky", "locky@example.com", PASSWORD)
        self.url = reverse("accounts:login")

    def tearDown(self):
        cache.clear()

    def wrong_password(self, times):
        for _ in range(times):
            self.client.post(self.url, {"username": "locky", "password": "wrong-pass-1"})

    def test_correct_password_is_refused_after_five_wrong_ones(self):
        self.wrong_password(5)
        response = self.client.post(self.url, {"username": "locky", "password": PASSWORD})
        self.assertEqual(response.status_code, 200)
        self.assertIn("Too many failed login attempts", response.content.decode())

    def test_each_wrong_password_says_how_many_tries_are_left(self):
        for left in (4, 3, 2):
            response = self.client.post(self.url, {"username": "locky", "password": "wrong-pass-1"})
            self.assertContains(response, f"You have {left} attempts left")

    def test_the_last_try_says_there_is_one_attempt_left_in_the_singular(self):
        self.wrong_password(3)
        response = self.client.post(self.url, {"username": "locky", "password": "wrong-pass-1"})
        self.assertContains(response, "You have 1 attempt left")

    def test_the_fifth_wrong_password_says_the_username_is_now_locked(self):
        self.wrong_password(4)
        response = self.client.post(self.url, {"username": "locky", "password": "wrong-pass-1"})
        self.assertContains(response, "This username is now locked for 5 minutes.")

    def test_four_wrong_passwords_do_not_lock_the_account(self):
        self.wrong_password(4)
        response = self.client.post(self.url, {"username": "locky", "password": PASSWORD})
        self.assertRedirects(response, reverse("accounts:dashboard"))

    def test_a_correct_login_clears_the_count(self):
        self.wrong_password(4)
        self.client.post(self.url, {"username": "locky", "password": PASSWORD})
        self.client.logout()
        self.wrong_password(4)
        response = self.client.post(self.url, {"username": "locky", "password": PASSWORD})
        self.assertRedirects(response, reverse("accounts:dashboard"))

    def test_the_lockout_is_logged(self):
        self.wrong_password(5)
        with self.assertLogs("accounts", level="WARNING") as logs:
            self.client.post(self.url, {"username": "locky", "password": PASSWORD})
        self.assertTrue(any("login blocked" in line for line in logs.output))


# The demo command
class SeedDemoTests(TestCase):
    def test_refuses_to_run_when_debug_is_off(self):
        with self.assertRaises(CommandError):
            call_command("seed_demo", stdout=StringIO())

    @override_settings(DEBUG=True)
    def test_runs_again_to_reset_the_demo(self):
        call_command("seed_demo", stdout=StringIO())
        waiting = User.objects.get(username="demo_pending_researcher")
        waiting.approved = True
        waiting.save()
        participant = User.objects.get(username="demo_participant")
        study = Study.objects.get(title="Sleep and study habits")
        Application.objects.create(participant=participant, study=study)
        admin = User.objects.get(username="demo_admin")
        admin.set_password("something-else")
        admin.save()

        call_command("seed_demo", stdout=StringIO())

        self.assertFalse(User.objects.get(username="demo_pending_researcher").approved)
        self.assertEqual(Application.objects.count(), 0)
        self.assertTrue(User.objects.get(username="demo_admin").check_password("Demo1234"))


# Deleting your own account
class DeleteAccountTests(TestCase):
    def setUp(self):
        self.url = reverse("accounts:delete_account")
        self.user = User.objects.create_user("goner", "goner@example.com", PASSWORD)
        self.client.force_login(self.user)

    def test_the_page_loads_and_the_dashboard_links_to_it(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        self.assertIn(self.url, self.client.get(reverse("accounts:dashboard")).content.decode())

    def test_wrong_password_keeps_the_account(self):
        response = self.client.post(self.url, {"password": "wrong"})
        self.assertContains(response, "That password is not right.")
        self.assertTrue(User.objects.filter(username="goner").exists())

    def test_the_deleted_message_shows_on_the_page_you_land_on(self):
        response = self.client.post(self.url, {"password": PASSWORD}, follow=True)
        self.assertContains(response, "have been deleted")

    def test_right_password_deletes_the_account_profile_and_applications(self):
        researcher = User.objects.create_user(
            "boss", "boss@example.com", PASSWORD, role="researcher", approved=True
        )
        study = Study.objects.create(
            researcher=researcher, title="A study", description="x", time_commitment_minutes=5
        )
        Application.objects.create(participant=self.user, study=study)
        response = self.client.post(self.url, {"password": PASSWORD})
        self.assertRedirects(response, reverse("home"))
        self.assertFalse(User.objects.filter(username="goner").exists())
        self.assertEqual(ParticipantProfile.objects.count(), 0)
        self.assertEqual(Application.objects.count(), 0)
        self.assertTrue(User.objects.filter(username="boss").exists())
        self.assertEqual(Study.objects.count(), 1)

    def test_the_person_is_logged_out(self):
        self.client.post(self.url, {"password": PASSWORD})
        response = self.client.get(reverse("accounts:dashboard"))
        self.assertRedirects(response, "/accounts/login/?next=/accounts/dashboard/")

    def test_the_deletion_is_logged(self):
        with self.assertLogs("accounts", level="INFO") as logs:
            self.client.post(self.url, {"password": PASSWORD})
        self.assertTrue(any("account deleted: 'goner'" in line for line in logs.output))

    def test_the_email_can_be_used_again(self):
        self.client.post(self.url, {"password": PASSWORD})
        self.client.post(reverse("accounts:register"), {**REGISTER_DATA, "email": "goner@example.com"})
        self.assertTrue(User.objects.filter(email="goner@example.com").exists())

    def test_researchers_cannot_use_it(self):
        self.client.force_login(
            User.objects.create_user("res", "res@example.com", PASSWORD, role="researcher")
        )
        self.assertEqual(self.client.get(self.url).status_code, 403)

    def test_logged_out_goes_to_login(self):
        self.client.logout()
        self.assertEqual(self.client.get(self.url).status_code, 302)


# The site has to work without internet, so nothing may load from another address
class OfflineTests(TestCase):
    EXTERNAL = re.compile(r"""(?:src|href)=["']https?://|url\(["']?https?://|@import\s+["']?https?://""")

    def test_templates_and_static_files_only_use_local_addresses(self):
        for folder in ("templates", "static/css", "static/js"):
            for path in (settings.BASE_DIR / folder).rglob("*"):
                if path.suffix in (".html", ".css", ".js"):
                    self.assertIsNone(self.EXTERNAL.search(path.read_text()), path.name)

    def test_the_fonts_are_kept_in_the_project(self):
        for name in ("Outfit-latin.woff2", "PlayfairDisplay-latin.woff2"):
            self.assertTrue((settings.BASE_DIR / "static" / "fonts" / name).exists(), name)


# Text has to be easy to read: each pair needs a contrast of at least 4.5 to 1, the target in the front end spec
class ColourTests(TestCase):
    PAIRS = [
        ("white", "blue-ui"),
        ("ink", "orange"),
        ("white", "red"),
        ("white", "purple"),
        ("link", "white"),
        ("teal", "white"),
        ("green", "white"),
        ("red", "white"),
        ("orange-text", "white"),
        ("muted", "white"),
        ("purple", "white"),
        ("navy", "white"),
        ("ink", "white"),
    ]

    @staticmethod
    def brightness(colour):
        values = [int(colour[i : i + 2], 16) / 255 for i in (1, 3, 5)]
        red, green, blue = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in values]
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    def test_text_and_background_colours_are_easy_to_read(self):
        css = (settings.BASE_DIR / "static" / "css" / "style.css").read_text()
        colours = dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", css))
        for text, background in self.PAIRS:
            lighter, darker = sorted(
                (self.brightness(colours[text]), self.brightness(colours[background])), reverse=True
            )
            self.assertGreaterEqual((lighter + 0.05) / (darker + 0.05), 4.5, f"{text} on {background}")
