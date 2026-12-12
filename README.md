# Studyflow · AI Study Planner

A local-first Streamlit study planner with student and admin workspaces, seeded SQLite data, interactive analytics, and lightweight scikit-learn recommendations.

## Run locally

```powershell
pip install -r requirements.txt
streamlit run app.py
```

The SQLite database is created as `study_planner.db` beside the application on first run. Set `STUDY_PLANNER_DB` to use a different local database path.

## Local sample account

- Student: `student@example.com` / `study123` (local sample data only)

New registrations are student accounts. Passwords are stored as salted PBKDF2 hashes. The local forgot-password flow displays its short-lived, single-use token in the app rather than sending email. For a fresh install, configure an admin with the Community Cloud secrets described below.

## What's included

- Student dashboard, subjects, weekly planner, tasks, calendar, focus timer, progress reports, notes, PDF text import, study helper, profile and notifications.
- Admin analytics, user and global-subject management, recommendation settings, announcements, CSV/PDF reports, and feedback replies.
- SQLite persistence and sample student, subjects, tasks, study logs, quiz scores, and notifications on a fresh database.
- A Random Forest syllabus-risk estimate, urgency/priority-aware subject recommendations, quiz-based weak-subject analysis, and goal/break suggestions.

The study assistant uses local notes and deterministic study prompts; it does not call an external language model or transmit uploaded material.

## Deploy to Streamlit Community Cloud

1. Push the app source to a GitHub repository. Include `app.py`, `database.py`, `ml_engine.py`, `user_pages.py`, `admin_pages.py`, `requirements.txt`, and `.streamlit/config.toml`. Do **not** publish `study_planner.db`, `.venv`, or credentials.
2. Sign in at [share.streamlit.io](https://share.streamlit.io/) with GitHub and authorize the repository.
3. Choose **Create app**, select the repository, branch, and `app.py` as the entrypoint, then deploy.
4. In **Advanced settings → Secrets**, set a unique admin identity and a strong password:

   ```toml
   bootstrap_admin_email = "your-admin@example.com"
   bootstrap_admin_password = "use-a-unique-password-of-at-least-12-characters"
   ```

   Never commit these values to GitHub. They are read once to create the initial admin account; the password is stored as a salted hash.
5. On first startup, Community Cloud creates a fresh `study_planner.db` with sample student data and your configured admin. The local demo account is intentionally shared sample data, not private. Its local filesystem is not a durable database: data can be lost when the app restarts or is redeployed. Use a managed external database before relying on cloud persistence or inviting real users.
6. For public or multi-user production use, replace the local reset-token display with a real email flow and move user data to a managed database.

The database, virtual environment, secrets, and editor files are excluded by `.gitignore`.
