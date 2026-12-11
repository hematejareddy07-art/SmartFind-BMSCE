# SmartFind BMSCE — Online deployment preparation

This folder is prepared for a Render Python web service, PostgreSQL database, Cloudinary image storage, and SMTP email verification.

## Before making the site public

1. Push this folder's contents to a GitHub repository (the `app.py`, `templates/`, `static/`, and `requirements.txt` should be at the repository root).
2. Create a PostgreSQL database with a provider that gives you a connection URL. Put its connection URL in Render as `DATABASE_URL`. The app supports `postgres://` and `postgresql://` URLs and converts them to the psycopg 3 SQLAlchemy dialect.
3. Create a Cloudinary account and set its `CLOUDINARY_URL` in Render. This is required for persistent image uploads on an ephemeral web host.
4. Configure SMTP variables in Render (`SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `MAIL_FROM`) so verification codes are emailed. Never put credentials in GitHub or in this ZIP.
5. In Render, create a new Web Service connected to the GitHub repository. Build command: `pip install -r requirements.txt`. Start command: `gunicorn app:app`.
6. Add all required environment variables. `SECRET_KEY` should be a long random secret; Render's generated value can be used.
7. After deployment, test registration, email OTP, login, photo upload, dashboard visibility, private messages, and status updates from two separate accounts and from a phone.

## Important limitations and safety

- This is a student-project MVP, not yet a fully hardened public service. Before inviting the whole college, add CSRF protection, rate limiting for registration/login/OTP/messaging, an admin moderation/reporting workflow, database backups, and a privacy notice/terms.
- Domain validation plus email OTP proves access to an `@bmsce.ac.in` mailbox; it does not independently prove current student status. USN is collected but is not checked against a college roster.
- Do not use fake email addresses. Test OTP delivery using real, accessible college mailboxes.
- Render's default filesystem is ephemeral. Cloudinary is used for hosted images; PostgreSQL is used for hosted records. Do not use SQLite or local `static/uploads` as production storage.
- The website has no fixed registration count in its current code.
- Free hosting/database plans can sleep, pause, expire, or have usage limits. Check the current provider terms before relying on the site for an ongoing college-wide service.

## Local development

`python -m pip install -r requirements.txt`

`python app.py`

Open `http://127.0.0.1:5000`. For local testing without Cloudinary, uploaded images are saved locally. If SMTP is not configured, OTP is printed to the terminal for local development only.
