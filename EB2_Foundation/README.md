# EB2's Research Recruitment App

A website that matches people to research studies. Researchers post studies with criteria,
participants fill in one profile and only see the studies they qualify for, and they apply
with consent. An admin approves researchers before they can post.

Made with Django, Bootstrap and SQLite. 

Source code: https://github.com/kieranabc123/Research-Recruitment-


## Run it

You need Python 3.10 or newer. Open a terminal in the folder that has `manage.py`.

1. Make a virtual environment:
   ```
   python -m venv .venv
   source .venv/bin/activate
   .venv\Scripts\activate
   ```
2. Install the packages:
   ```
   pip install -r requirements.txt
   ```
3. Make your `.env` file with `cp .env.example .env`.
   Then make a secret key and paste it after `SECRET_KEY=` in `.env`:
   ```
   python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```
4. Make the database and the demo accounts:
   ```
   python manage.py migrate
   python manage.py seed_demo
   ```
5. Start the site and open http://127.0.0.1:8000:
   ```
   python manage.py runserver
   ```


## Demo accounts

All of them use the password `Demo1234`. Run `seed_demo` again at any time to put the demo
back to a clean start. It only runs when `DEBUG` is on, because the password is public.

| Username | Role | Notes |
|---|---|---|
| `demo_admin` | Admin | Opens the admin site at `/admin/` |
| `demo_researcher` | Researcher | Approved. Owns the sample studies |
| `demo_pending_researcher` | Researcher | Waiting for approval |
| `demo_participant` | Participant | Complete profile: 18-24, undergraduate, no health condition |
| `participant1` to `participant5` | Participant | Random profiles |


## What each person can do

- **Visitor:** sign up as a participant or a researcher (never as an admin, the terms box has
  to be ticked and an email can only be used once), log in, or ask for a password reset. The
  reset page asks for the email twice, and the link is printed in the terminal.

- **Participant:** fill in a profile of bands (age band, education level, and a health answer
  that needs a ticked consent box), see how much of it is filled in, see the studies they qualify
  for, apply with consent, withdraw, change their password, and delete their account.
  The dashboard shows three numbers: pending applications, accepted ones, and studies open to them.

- **Researcher:** after an admin approves them, see the numbers for each study, create and edit
  studies with tick boxes for the bands they accept, accept or reject applicants, and download
  the accepted participants as a CSV (username, email and dates).

- **Admin:** approve or reject researchers in `/admin/`. The researcher is emailed the decision.

- **Security:** people are logged out after 30 minutes, 5 wrong passwords in a row lock a username for 5 minutes (each wrong password says how many tries are left), and logins, decisions and changes are written to logs/activity.log.


## The design

It is suitable for both phones and desktop screens. It also works without internet, because Bootstrap's CSS, the two fonts (Outfit and Playfair Display) and the tab icon are stored inside the project instead of being loaded from the web. The fonts use the SIL Open Font License and Bootstrap uses the MIT licence, and the licences are next to the files.


## Tests

```
python manage.py test
```

## Not built yet

- Reminder emails:  The study sessions are stored, but nothing sends a reminder.
- Real emails: The reset, approval and decision emails only print in the terminal, and the site shows a
  "Demo mode" notice when that happens.
- Search and filter on the study list, and the inbox shown in the wireframes.
- Hosting and the production security settings.
