# EB2 Study Matching

A site that matches people to research studies. Researchers post studies with
criteria, participants fill in one profile and only see the studies they qualify
for, and they apply with consent.

The three developers each built one part separately: the foundation, the matching and
the study pages. The parts were then merged, and the rules for applications were
written at the merge to connect the pages to the matching.

| Part | What it covers |
|---|---|
| Foundation | setup, login and roles, researcher approval, the database models |
| Matching | who qualifies for a study, and whether a study is open |
| Study pages | the participant and researcher pages |
| Applications | applying with consent, accepting and rejecting, withdrawing |

## Set it up in PyCharm

You need Python 3.10 or newer and PyCharm (Community or Professional both work).

1. **Open the project.** In PyCharm choose File > Open and pick the folder that
   has `manage.py` in it. If PyCharm asks you to create a virtual environment from
   `requirements.txt`, say yes and skip to step 3.
2. **Make the virtual environment.** Go to File > Settings (on a Mac:
   PyCharm > Settings), then Project > Python Interpreter > Add Interpreter > Add
   Local Interpreter > Virtualenv Environment > New, and click OK.
3. **Install the packages.** Open the Terminal tab at the bottom of PyCharm
   (Alt+F12). The line should start with `(.venv)`, which means the environment is
   on. Run:
   ```
   pip install -r requirements.txt
   ```
4. **Make your `.env` file.** In the same Terminal run:
   ```
   cp .env.example .env
   ```
   Then make a secret key:
   ```
   python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```
   Open `.env` in PyCharm and paste the key after `SECRET_KEY=`, replacing the
   placeholder text. Everyone makes their own key and `.env` never goes on GitHub.
5. **Make the database and the demo accounts.** In the Terminal run:
   ```
   python manage.py migrate
   python manage.py seed_demo
   ```
6. **Run the site.** Go to Run > Edit Configurations > the + button > Python and fill in:
   Name `runserver`, Script path `manage.py` (pick the file in the project),
   Parameters `runserver`. Click OK, then press the green play button and open
   http://127.0.0.1:8000 in your browser. (In PyCharm Professional you can pick
   "Django server" instead of "Python".) You can also just type
   `python manage.py runserver` in the Terminal.
7. **Run the tests.** In the Terminal run `python manage.py test`.

If a command says `python` is not found, try `python3`. If the Terminal line does
not start with `(.venv)`, check step 2.

## Demo accounts

`seed_demo` makes these. They all use the password `Demo1234`. Run it again at any
time to put the demo back to a clean start: the passwords, the waiting researcher, the
sample studies and their applications. It only runs when `DEBUG` is on, because the
password is public.

| Username | Role | Notes |
|---|---|---|
| `demo_admin` | Admin | Opens the admin site at `/admin/` |
| `demo_researcher` | Researcher | Approved. Owns the sample studies |
| `demo_pending_researcher` | Researcher | Not approved yet, use it to test approval |
| `demo_participant` | Participant | Complete profile: 18-24, undergraduate, no health condition |
| `participant1` to `participant5` | Participant | Random profiles |

To make your own admin account, run `python manage.py createsuperuser`.

## Trying the whole journey

1. Log in as `demo_participant`, open Studies and pick "Sleep and study habits".
2. Tick the consent box and press Apply. Without the tick it is refused.
3. Log out and log in as `demo_researcher`. Open My studies, then Applicants, and press Accept.
4. Log back in as `demo_participant`. My applications now says Accepted, and you can withdraw.

The study list only shows studies the participant qualifies for. "Living with a
long-term condition" is hidden from `demo_participant` because they answered no.

## Foundation: login, roles and approval

- Anyone can sign up as a participant or a researcher, never as an admin. The terms
  box has to be ticked (the wording is on `/terms/`) and an email can only be used once.
- Researchers start unapproved. An admin opens `/admin/`, ticks them under Users and
  picks "Approve selected researchers" or "Reject selected researchers". The
  researcher gets an email and sees the decision on their dashboard.
- Participants fill in their bands at `/accounts/profile/`. A "yes" or "no" on health
  needs the consent box ticked. After a save the profile can't be changed again for
  `PROFILE_EDIT_COOLDOWN_MINUTES` (10 by default, in `settings.py`).
- "Forgot your password?" is on the log in page, and "Change password" is in the
  menu. While we develop, emails print in the terminal where `runserver` is running.
- People are logged out after 30 minutes. After 5 wrong passwords in a row a username
  is locked out for 5 minutes (`MAX_FAILED_LOGINS` and `LOCKOUT_MINUTES` in `settings.py`).
- A participant can delete their account from the dashboard (it asks for their password
  again). That removes their profile and their applications too.
- Logins, failed logins, researcher decisions, profile changes, applications and deleted
  accounts are written to `logs/activity.log`, never with passwords or profile answers.

To protect a page, put the decorator on it:
```python
from accounts.permissions import role_required

@role_required("participant")
def my_page(request): ...

@role_required("researcher", approved=True)
def another_page(request): ...
```
Logged out people go to the login page and the wrong role gets the 403 page.

## Matching and applications

- A study lists the bands it accepts for age, education and health. An empty list
  means anyone can take part. "Prefer not to say" only matches a study that accepts it
  or leaves that list empty.
- A study is open when its status is open and its deadline has not passed. The
  deadline day itself still counts.
- To apply, the participant needs a complete profile and has to meet the criteria. The
  study has to be open and not full. If it has consent text, the box has to be ticked
  and we save when it was. Each person can apply once, but after withdrawing they can
  apply again.
- A researcher can accept or reject an application that is still pending, and the
  participant is emailed the decision (it prints in the terminal while we develop). A study
  is full when its accepted applications reach `max_participants`, and nobody more can be
  accepted. The study page shows how many places are left.
- A participant can withdraw a pending or accepted application.

## The study pages

| Page | Address | Who | What it does |
|---|---|---|---|
| Studies | `/pages/studies/` | Participant | the studies they qualify for, once their profile is complete |
| A study | `/pages/studies/<id>/` | Participant | the details, the consent information, and Apply (or why there is no button) |
| My applications | `/pages/my-applications/` | Participant | the status of each application, and Withdraw |
| My studies | `/pages/researcher/studies/` | Approved researcher | their studies and how many applied |
| New and edit study | `/pages/researcher/studies/new/` | Approved researcher | the study form, with tick boxes for the bands |
| Applicants | `/pages/researcher/studies/<id>/applicants/` | Approved researcher | Accept and Reject for pending applications, and a CSV of the accepted participants (username, email and dates) |

## How the parts connect

| Function | File | Used by |
|---|---|---|
| `check_eligibility(participant, study)` returns `(eligible, failed)` | `studies/matching.py` | applying, the study page |
| `study_reasons(study)` returns `(is_open, reasons)` | `studies/matching.py` | applying, the study page |
| `eligible_studies(participant)` returns the studies a person can take part in | `studies/matching.py` | the study list |
| `apply_to_study(user, study, consent_given)` | `studies/applications.py` | the Apply button |
| `decide_application(application, accept)` | `studies/applications.py` | Accept and Reject |
| `withdraw_application(application)` | `studies/applications.py` | Withdraw |
| `spaces_left(study)` returns the places left, or `None` with no limit | `studies/applications.py` | the study page, `study_is_full` |
| `@role_required(...)` | `accounts/permissions.py` | every page |

The functions take a participant's profile and a study object. When the rules say no,
`applications.py` raises `ApplicationError` with a message the page shows to the person.

## What is where

```
config/            settings.py (reads .env, sessions, logging) and urls.py
accounts/          User, ParticipantProfile, register, login, passwords, the profile page
  permissions.py   the @role_required decorator
  signals.py       the activity log
  management/commands/seed_demo.py   the demo accounts and studies
studies/           the models, matching.py, applications.py,
                   and the pages (page_views.py, page_urls.py, forms.py)
templates/         base.html, the account pages, and studies/ for the study pages
static/bootstrap/  Bootstrap 5.3.3, kept in the project so the site works without internet
```

## The models

**User** (`accounts.User`): the normal Django user plus `role` (`participant`,
`researcher` or `admin`), `approved`, `rejected` and `terms_accepted_at`.
Participants are approved straight away and superusers are always admins.

**ParticipantProfile** (`accounts`): one per participant, made automatically when a
participant account is saved. The fields are bands: `age_band`, `education_level`,
`health_condition`. `sensitive_consent` and `sensitive_consent_at` record consent for
the health answer, and `last_edited_at` is what the edit cooldown checks.

**Study** (`studies`): `researcher`, `title`, `description`, `time_commitment_minutes`,
`reward`, `status` (draft, open or closed), `category`, `max_participants`,
`start_date`, `end_date`, `application_deadline` and `consent_text` (the consent form
people read before applying). It also has three lists of accepted bands:
`allowed_age_bands`, `allowed_education_levels` and `allowed_health_conditions`.

**StudySession** (`studies`): `study` and `starts_at`, one for each date and time a
study meets. Sessions are added on the study's page in the admin and shown on the
study page.

**Application** (`studies`): `participant`, `study`, `status` (pending, accepted,
rejected or withdrawn), `applied_at` and `consented_at`. A participant can only
apply once to each study.

## Changing the models

1. Edit `models.py`.
2. Run `python manage.py makemigrations` then `python manage.py migrate`.
3. Commit the new file in the `migrations` folder with your change.

Pull before you migrate.

## Not built yet

- Reminder emails. The study sessions are stored, but nothing sends a reminder yet.
- Real emails. The password reset, approval and decision emails only print in the terminal.
- Search and filter on the study list.
- Hosting and the production security settings.

## Git

Never commit `.env`, `db.sqlite3` or the `logs` folder, the `.gitignore` already
leaves them out (and `.venv` and `.idea` too). In PyCharm use the Git menu to make
a branch, then Commit and Push.
