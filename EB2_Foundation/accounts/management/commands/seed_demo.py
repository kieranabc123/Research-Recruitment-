import random
from datetime import date, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from faker import Faker

from accounts.models import ParticipantProfile, User
from studies.models import Application, Study

# Every demo account uses this password. Demo only, never use it on a real site.
DEMO_PASSWORD = "Demo1234"


# Demo data: puts the demo accounts, studies and applications back to a clean start, so run it again before each demo
class Command(BaseCommand):
    help = "Reset the demo accounts, studies and applications (development only)"

    def handle(self, *args, **options):
        # the password is public, so this must never run on a real site
        if not settings.DEBUG:
            raise CommandError("seed_demo only runs when DEBUG is True.")

        fake = Faker("en_GB")
        Faker.seed(42)
        rng = random.Random(42)

        admin = User.objects.filter(username="demo_admin").first()
        if admin:
            admin.set_password(DEMO_PASSWORD)
            admin.save()
        else:
            User.objects.create_superuser("demo_admin", "admin@example.com", DEMO_PASSWORD)

        # researchers: one approved and one still waiting
        researcher = self._researcher("demo_researcher", "researcher@example.com", approved=True)
        self._researcher("demo_pending_researcher", "pending@example.com", approved=False)

        # participants: one fixed one, then five with random fake profiles
        self._participant("demo_participant", "participant@example.com", "18-24", "undergraduate", "no")
        for i in range(1, 6):
            self._participant(
                f"participant{i}",
                fake.email(),
                rng.choice(ParticipantProfile.AgeBand.values),
                rng.choice(ParticipantProfile.Education.values),
                rng.choice(ParticipantProfile.Health.values),
            )

        # studies: deadlines are counted from today so they never go out of date
        in_a_month = date.today() + timedelta(days=30)
        consent = "You agree to take part. You can leave at any time and your answers stay anonymous."
        studies = [
            dict(
                title="Sleep and study habits",
                description="A 20 minute online questionnaire about how sleep affects studying.",
                time_commitment_minutes=20,
                reward="5 pound voucher",
                category="psychology",
                status=Study.Status.OPEN,
                application_deadline=in_a_month,
                consent_text=consent,
                allowed_age_bands=["18-24", "25-34"],
                allowed_education_levels=["undergraduate", "postgraduate"],
            ),
            dict(
                title="Everyday memory task",
                description="A short in-person memory task. Anyone can take part.",
                time_commitment_minutes=15,
                reward="No reward",
                category="psychology",
                status=Study.Status.OPEN,
                application_deadline=in_a_month,
                consent_text=consent,
            ),
            dict(
                title="Living with a long-term condition",
                description="An interview about daily life with a long-term health condition.",
                time_commitment_minutes=45,
                reward="10 pound voucher",
                category="health",
                status=Study.Status.OPEN,
                application_deadline=in_a_month,
                consent_text=consent,
                allowed_health_conditions=["yes"],
            ),
            dict(
                title="Early bird survey",
                description="This study stopped taking applications yesterday.",
                time_commitment_minutes=10,
                status=Study.Status.OPEN,
                application_deadline=date.today() - timedelta(days=1),
            ),
            dict(
                title="Draft: exercise survey",
                description="Not published yet.",
                time_commitment_minutes=10,
                status=Study.Status.DRAFT,
            ),
        ]
        for data in studies:
            Study.objects.get_or_create(researcher=researcher, title=data["title"], defaults=data)
        Application.objects.filter(study__researcher=researcher).delete()

        self.stdout.write(self.style.SUCCESS("Demo data ready."))
        self.stdout.write(f"All demo accounts use the password: {DEMO_PASSWORD}")
        self.stdout.write(
            "Usernames: demo_admin, demo_researcher, demo_pending_researcher, "
            "demo_participant, participant1-5"
        )

    def _researcher(self, username, email, approved):
        user, _ = User.objects.get_or_create(
            username=username,
            defaults={"email": email, "role": User.Role.RESEARCHER, "approved": approved},
        )
        # back to the starting state, so the approval can be demoed again
        user.approved = approved
        user.rejected = False
        user.set_password(DEMO_PASSWORD)
        user.save()
        return user

    def _participant(self, username, email, age, education, health):
        user, _ = User.objects.get_or_create(
            username=username, defaults={"email": email, "role": User.Role.PARTICIPANT}
        )
        user.set_password(DEMO_PASSWORD)
        user.save()

        # the profile is made when the user is saved, so just fill it in
        profile = user.profile
        profile.age_band = age
        profile.education_level = education
        profile.health_condition = health
        profile.last_edited_at = None
        profile.save()
