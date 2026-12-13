import os, re, secrets, smtplib, hashlib
from datetime import datetime, timedelta
from email.message import EmailMessage
from functools import wraps

from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, abort
from flask_sqlalchemy import SQLAlchemy
from flask_login import LoginManager, UserMixin, login_user, login_required, logout_user, current_user
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename
from sqlalchemy.pool import NullPool

try:
    import cloudinary
    import cloudinary.uploader
except ImportError:
    cloudinary = None

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
app = Flask(__name__)
secret_key = os.getenv("SECRET_KEY")
if os.getenv("RENDER") and not secret_key:
    raise RuntimeError("Set a strong SECRET_KEY in the hosting provider environment variables.")
app.config["SECRET_KEY"] = secret_key or "local-development-only-change-me"
database_url = os.getenv("DATABASE_URL", "sqlite:///" + os.path.join(BASE_DIR, "smartfind.db"))
# Render and several managed databases provide postgres:// or postgresql:// URLs.
if database_url.startswith("postgres://"):
    database_url = database_url.replace("postgres://", "postgresql+psycopg://", 1)
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace("postgresql://", "postgresql+psycopg://", 1)
app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "poolclass": NullPool,
    "connect_args": {"connect_timeout": 10}
}
app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.config["UPLOAD_FOLDER"] = os.path.join(BASE_DIR, "static", "uploads")
ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}
COLLEGE_DOMAIN = "@bmsce.ac.in"

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
db = SQLAlchemy(app)
login_manager = LoginManager(app)
login_manager.login_view = "login"

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    usn = db.Column(db.String(30), unique=True, nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    verified = db.Column(db.Boolean, default=False)
    otp_hash = db.Column(db.String(64))
    otp_expires = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

class Item(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    kind = db.Column(db.String(10), nullable=False)  # LOST or FOUND
    title = db.Column(db.String(120), nullable=False)
    category = db.Column(db.String(50), nullable=False)
    description = db.Column(db.Text, nullable=False)
    location = db.Column(db.String(120), nullable=False)
    item_date = db.Column(db.String(30), nullable=False)
    image = db.Column(db.String(255), nullable=False)
    status = db.Column(db.String(20), default="ACTIVE")
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    owner = db.relationship("User", backref="items")

class Message(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    item_id = db.Column(db.Integer, db.ForeignKey("item.id"), nullable=False)
    sender_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    recipient_id = db.Column(db.Integer, db.ForeignKey("user.id"), nullable=False)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    sender = db.relationship("User", foreign_keys=[sender_id])
    recipient = db.relationship("User", foreign_keys=[recipient_id])
    item = db.relationship("Item")

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))

def valid_college_email(email):
    return bool(re.fullmatch(r"[A-Za-z0-9._%+-]+@bmsce\.ac\.in", email.strip(), re.I))

def otp_digest(code):
    return hashlib.sha256(code.encode()).hexdigest()

def send_otp(email, code):
    host = os.getenv("SMTP_HOST")
    user = os.getenv("SMTP_USER")
    password = os.getenv("SMTP_PASSWORD")
    port = int(os.getenv("SMTP_PORT", "587"))
    if not (host and user and password):
        app.logger.warning("SMTP is not configured. Development OTP for %s: %s", email, code)
        return False
    msg = EmailMessage()
    msg["Subject"] = "SmartFind BMSCE email verification"
    msg["From"] = os.getenv("MAIL_FROM", user)
    msg["To"] = email
    msg.set_content(f"Your SmartFind verification code is {code}. It expires in 10 minutes.")
    with smtplib.SMTP(host, port) as server:
        server.starttls()
        server.login(user, password)
        server.send_message(msg)
    return True

def allowed_image(filename):
    return "." in filename and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS

@app.route("/")
def index():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))
    return render_template("index.html")


@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        usn = request.form.get("usn", "").strip().upper()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not name or not usn or not valid_college_email(email) or len(password) < 8:
            flash("Enter all details, use your @bmsce.ac.in email, and choose a password of at least 8 characters.", "error")
            return redirect(url_for("register"))

        existing_user = User.query.filter(
            (User.email == email) | (User.usn == usn)
        ).first()

        if existing_user:
            if existing_user.email != email or existing_user.usn != usn:
                flash("That email or USN is already registered.", "error")
                return redirect(url_for("register"))

            if existing_user.verified:
                flash("This account is already verified. Please login.", "error")
                return redirect(url_for("login"))

            existing_user.name = name
            existing_user.password_hash = generate_password_hash(password)

            code = f"{secrets.randbelow(1000000):06d}"
            existing_user.otp_hash = otp_digest(code)
            existing_user.otp_expires = datetime.utcnow() + timedelta(minutes=10)
            db.session.commit()

            try:
                sent = send_otp(email, code)
            except Exception:
                app.logger.exception("Failed to send verification email")
                sent = False

            if sent:
                flash("A new verification code has been sent to your email.", "success")
            else:
                flash("Could not send verification email. Please contact the administrator.", "error")

            return redirect(url_for("verify", email=email))

        code = f"{secrets.randbelow(1000000):06d}"
        user = User(
            name=name,
            usn=usn,
            email=email,
            password_hash=generate_password_hash(password),
            otp_hash=otp_digest(code),
            otp_expires=datetime.utcnow() + timedelta(minutes=10)
        )
        db.session.add(user)
        db.session.commit()

        try:
            sent = send_otp(email, code)
        except Exception:
            app.logger.exception("Failed to send verification email")
            sent = False

        if sent:
            flash("Verification code sent to your BMSCE email.", "success")
        else:
            flash("Could not send verification email. Please contact the administrator.", "error")

        return redirect(url_for("verify", email=email))

    return render_template("register.html")


@app.route("/verify", methods=["GET", "POST"])
def verify():
    email = request.args.get("email", "").lower()
    user = User.query.filter_by(email=email).first()
    if not user:
        flash("Registration not found. Please register again.", "error")
        return redirect(url_for("register"))
    if request.method == "POST":
        code = request.form.get("otp", "").strip()
        if user.otp_hash and user.otp_expires and datetime.utcnow() <= user.otp_expires and secrets.compare_digest(user.otp_hash, otp_digest(code)):
            user.verified = True
            user.otp_hash = None
            user.otp_expires = None
            db.session.commit()
            login_user(user)
            flash("Email verified. Welcome to SmartFind!", "success")
            return redirect(url_for("dashboard"))
        flash("Invalid or expired code. Register again or request a new code.", "error")
    return render_template("verify.html", email=email)

@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        user = User.query.filter_by(email=email).first()
        if user and user.verified and check_password_hash(user.password_hash, password):
            login_user(user)
            return redirect(url_for("dashboard"))
        flash("Login failed. Check your details and make sure your college email is verified.", "error")
    return render_template("login.html")

@app.route("/logout")
@login_required
def logout():
    logout_user()
    return redirect(url_for("index"))

@app.route("/dashboard")
@login_required
def dashboard():
    lost = Item.query.filter_by(kind="LOST", status="ACTIVE").order_by(Item.created_at.desc()).all()
    found = Item.query.filter_by(kind="FOUND", status="ACTIVE").order_by(Item.created_at.desc()).all()
    return render_template("dashboard.html", lost=lost, found=found)

@app.route("/report/<kind>", methods=["GET", "POST"])
@login_required
def report(kind):
    kind = kind.upper()
    if kind not in ("LOST", "FOUND"):
        abort(404)
    if request.method == "POST":
        title = request.form.get("title", "").strip()
        category = request.form.get("category", "").strip()
        description = request.form.get("description", "").strip()
        location = request.form.get("location", "").strip()
        item_date = request.form.get("item_date", "").strip()
        photo = request.files.get("photo")
        if not all([title, category, description, location, item_date, photo]) or not photo.filename or not allowed_image(photo.filename):
            flash("Complete every field and upload a JPG, PNG or WEBP image (max 5 MB).", "error")
            return redirect(url_for("report", kind=kind.lower()))
        # Use cloud object storage in production so uploaded photos survive redeploys.
        if os.getenv("CLOUDINARY_URL"):
            if cloudinary is None:
                raise RuntimeError("Cloudinary SDK is missing. Install requirements.txt again.")
            result = cloudinary.uploader.upload(
                photo, folder="smartfind_bmsce", resource_type="image",
                allowed_formats=["jpg", "jpeg", "png", "webp"],
                transformation=[{"width": 1600, "height": 1600, "crop": "limit"}]
            )
            image_value = result["secure_url"]
        else:
            if os.getenv("RENDER"):
                flash("Photo storage is not configured yet. Please contact the administrator.", "error")
                return redirect(url_for("report", kind=kind.lower()))
            filename = secure_filename(f"{current_user.id}_{secrets.token_hex(8)}_{photo.filename}")
            photo.save(os.path.join(app.config["UPLOAD_FOLDER"], filename))
            image_value = filename
        item = Item(owner_id=current_user.id, kind=kind, title=title, category=category,
                    description=description, location=location, item_date=item_date, image=image_value)
        db.session.add(item)
        db.session.commit()
        flash("Your report is now visible to all verified BMSCE students.", "success")
        return redirect(url_for("dashboard"))
    return render_template("report.html", kind=kind)

@app.route("/item/<int:item_id>")
@login_required
def item_detail(item_id):
    item = db.session.get(Item, item_id) or abort(404)
    return render_template("item.html", item=item)

@app.route("/contact/<int:item_id>", methods=["POST"])
@login_required
def contact(item_id):
    item = db.session.get(Item, item_id) or abort(404)
    if item.owner_id == current_user.id:
        flash("You cannot message yourself about your own report.", "error")
        return redirect(url_for("item_detail", item_id=item.id))
    first_message = request.form.get("message", "").strip()
    if not first_message:
        flash("Write a message first.", "error")
        return redirect(url_for("item_detail", item_id=item.id))
    db.session.add(Message(item_id=item.id, sender_id=current_user.id,
                           recipient_id=item.owner_id, body=first_message))
    db.session.commit()
    return redirect(url_for("chat", item_id=item.id, other_id=item.owner_id))

@app.route("/chat/<int:item_id>/<int:other_id>", methods=["GET", "POST"])
@login_required
def chat(item_id, other_id):
    item = db.session.get(Item, item_id) or abort(404)
    if other_id == current_user.id:
        abort(403)
    other = db.session.get(User, other_id) or abort(404)
    # A conversation is accessible only to its two participants.
    participant_pair = Message.query.filter_by(item_id=item.id).filter(
        ((Message.sender_id == current_user.id) & (Message.recipient_id == other.id)) |
        ((Message.sender_id == other.id) & (Message.recipient_id == current_user.id))
    ).first()
    if current_user.id not in (item.owner_id, other.id) or participant_pair is None:
        abort(403)
    if request.method == "POST":
        body = request.form.get("body", "").strip()
        if body:
            db.session.add(Message(item_id=item.id, sender_id=current_user.id,
                                   recipient_id=other.id, body=body))
            db.session.commit()
        return redirect(url_for("chat", item_id=item.id, other_id=other.id))
    messages = Message.query.filter_by(item_id=item.id).filter(
        ((Message.sender_id == current_user.id) & (Message.recipient_id == other.id)) |
        ((Message.sender_id == other.id) & (Message.recipient_id == current_user.id))
    ).order_by(Message.created_at.asc()).all()
    return render_template("chat.html", item=item, other=other, messages=messages)

@app.route("/my-reports")
@login_required
def my_reports():
    items = Item.query.filter_by(owner_id=current_user.id).order_by(Item.created_at.desc()).all()
    return render_template("my_reports.html", items=items)

@app.route("/item/<int:item_id>/status", methods=["POST"])
@login_required
def update_status(item_id):
    item = db.session.get(Item, item_id) or abort(404)
    if item.owner_id != current_user.id:
        abort(403)
    status = request.form.get("status")
    if status not in ("ACTIVE", "RECOVERED", "CLOSED"):
        abort(400)
    item.status = status
    db.session.commit()
    flash("Report status updated.", "success")
    return redirect(url_for("my_reports"))

@app.route("/inbox")
@login_required
def inbox():
    msgs = Message.query.filter((Message.sender_id == current_user.id) | (Message.recipient_id == current_user.id)).order_by(Message.created_at.desc()).all()
    conversations = {}
    for m in msgs:
        other = m.recipient if m.sender_id == current_user.id else m.sender
        key = (m.item_id, other.id)
        conversations.setdefault(key, {"item": m.item, "other": other, "latest": m})
    return render_template("inbox.html", conversations=list(conversations.values()))

@app.context_processor
def inject_now():
    return {"year": datetime.utcnow().year}

with app.app_context():
    db.create_all()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")),
            debug=os.getenv("FLASK_DEBUG", "0") == "1")
