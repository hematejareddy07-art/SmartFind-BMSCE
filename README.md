# SmartFind – BMSCE Lost & Found

A Flask starter application for BMSCE students. Registration accepts only `@bmsce.ac.in` email addresses, and accounts must verify an emailed OTP before login.

## Included
- College-domain registration and OTP verification
- Login/logout and password hashing
- Lost and found reports with image uploads
- Shared feed for verified users
- Private, item-specific conversations between the report owner and a contacting student
- Inbox and personal report management
- Mark reports Active, Recovered, or Closed

## Run locally
1. Install Python 3.10+.
2. Create and activate a virtual environment.
3. Install dependencies: `pip install -r requirements.txt`
4. Copy `.env.example` to `.env` and set a strong `SECRET_KEY`.
5. Configure SMTP variables in your environment if you want OTP emails delivered. With SMTP unset, the OTP is printed in the Flask terminal for local testing only.
6. Start: `python app.py`
7. Open `http://127.0.0.1:5000`.

## Important before real deployment
- This is a development MVP, not a production-hardened service.
- Set a strong secret key; turn off debug mode; use HTTPS.
- Configure a real SMTP sender and test deliverability.
- Add rate limiting to registration, OTP verification, login, and messaging.
- Add CSRF protection, moderation/reporting, backups, and an admin role.
- Use managed object storage for uploaded photos and a production database such as PostgreSQL.
- Validate that the college domain is actually controlled by BMSCE. Domain checking plus OTP proves control of that email address, not current student status; for stronger eligibility, verify USN/student status against an approved college roster or admin process.
- Private messages are restricted by server-side conversation membership checks. Do not expose message endpoints without authentication.
- Image upload limit is 5 MB; accepted formats are JPG, JPEG, PNG, WEBP.

## ML image matching
This starter version includes working reporting and private messaging. ML image similarity is not enabled yet. It should be added as a separate, tested module (for example, MobileNetV2 feature embeddings + cosine similarity) after the core application is running. A visual match must be treated as a suggestion, not proof of ownership.
