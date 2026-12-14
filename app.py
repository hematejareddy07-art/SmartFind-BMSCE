
import os
import re
import secrets
from datetime import datetime

from flask import (
    Flask, render_template, request, redirect,
    url_for, flash, abort
)
from flask_sqlalchemy import SQLAlchemy
from flask_login import (
    LoginManager, UserMixin, login_user,
    login_required, logout_user, current_user
)
from werkzeug.security import (
    generate_password_hash, check_password_hash
)
from werkzeug.utils import secure_filename
from sqlalchemy.pool import NullPool

from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity

try:
    import cloudinary
    import cloudinary.uploader
except ImportError:
    cloudinary = None


# --------------------------------------------------
# APP CONFIGURATION
# --------------------------------------------------

BASE_DIR = os.path.abspath(os.path.dirname(__file__))

app = Flask(__name__)

secret_key = os.getenv("SECRET_KEY")

if os.getenv("RENDER") and not secret_key:
    raise RuntimeError(
        "Set a strong SECRET_KEY in the hosting provider environment variables."
    )

app.config["SECRET_KEY"] = secret_key or "local-development-only-change-me"

database_url = os.getenv(
    "DATABASE_URL",
    "sqlite:///" + os.path.join(BASE_DIR, "smartfind.db")
)

if database_url.startswith("postgres://"):
    database_url = database_url.replace(
        "postgres://", "postgresql+psycopg://", 1
    )
elif database_url.startswith("postgresql://"):
    database_url = database_url.replace(
        "postgresql://", "postgresql+psycopg://", 1
    )

app.config["SQLALCHEMY_DATABASE_URI"] = database_url
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False

if database_url.startswith("postgresql"):
    app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
        "poolclass": NullPool,
        "connect_args": {"connect_timeout": 10}
    }

app.config["MAX_CONTENT_LENGTH"] = 5 * 1024 * 1024
app.config["UPLOAD_FOLDER"] = os.path.join(
    BASE_DIR, "static", "uploads"
)

ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg", "webp"}

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

db = SQLAlchemy(app)

login_manager = LoginManager(app)
login_manager.login_view = "login"


# --------------------------------------------------
# DATABASE MODELS
# --------------------------------------------------

class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    usn = db.Column(db.String(30), unique=True, nullable=False)
    email = db.Column(db.String(150), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    verified = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)


class Item(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False
    )
    kind = db.Column(db.String(10), nullable=False)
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
    item_id = db.Column(
        db.Integer, db.ForeignKey("item.id"), nullable=False
    )
    sender_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False
    )
    recipient_id = db.Column(
        db.Integer, db.ForeignKey("user.id"), nullable=False
    )
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    sender = db.relationship("User", foreign_keys=[sender_id])
    recipient = db.relationship("User", foreign_keys=[recipient_id])
    item = db.relationship("Item")


# --------------------------------------------------
# LOGIN MANAGEMENT
# --------------------------------------------------

@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# --------------------------------------------------
# HELPER FUNCTIONS
# --------------------------------------------------

def valid_college_email(email):
    return bool(
        re.fullmatch(
            r"[A-Za-z0-9._%+-]+@bmsce\.ac\.in",
            email.strip(),
            re.I
        )
    )


def allowed_image(filename):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in ALLOWED_EXTENSIONS
    )


# --------------------------------------------------
# MACHINE LEARNING HELPER
# TF-IDF + COSINE SIMILARITY
# --------------------------------------------------

def item_text(item):
    """
    Combine title, category, description and location
    into one text document for ML comparison.
    """
    return " ".join([
        item.title or "",
        item.category or "",
        item.description or "",
        item.location or ""
    ])


def find_item_matches(source_item, candidate_items):
    """
    Compare one item with opposite-kind reports.
    Returns similarity scores as percentages.
    """

    if not candidate_items:
        return []

    documents = [item_text(source_item)]

    documents.extend(
        item_text(candidate) for candidate in candidate_items
    )

    try:
        vectorizer = TfidfVectorizer(
            stop_words="english",
            ngram_range=(1, 2)
        )

        tfidf_matrix = vectorizer.fit_transform(documents)

        scores = cosine_similarity(
            tfidf_matrix[0:1],
            tfidf_matrix[1:]
        ).flatten()

    except ValueError:
        return []

    results = []

    for candidate, score in zip(candidate_items, scores):

        percentage = round(float(score) * 100, 1)

        # Initial minimum suggestion threshold: 20%.
        if percentage >= 20:
            results.append({
                "own_item": source_item,
                "match_item": candidate,
                "lost_item": (
                    source_item
                    if source_item.kind == "LOST"
                    else candidate
                ),
                "found_item": (
                    candidate
                    if source_item.kind == "LOST"
                    else source_item
                ),
                "similarity": percentage
            })

    return results


# --------------------------------------------------
# HOME PAGE
# --------------------------------------------------

@app.route("/")
def index():

    if current_user.is_authenticated:
        return redirect(url_for("dashboard"))

    return render_template("index.html")


# --------------------------------------------------
# STUDENT REGISTRATION
# --------------------------------------------------

@app.route("/register", methods=["GET", "POST"])
def register():

    if request.method == "POST":

        name = request.form.get("name", "").strip()
        usn = request.form.get("usn", "").strip().upper()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if (
            not name
            or not usn
            or not valid_college_email(email)
            or len(password) < 8
        ):
            flash(
                "Enter all details, use your @bmsce.ac.in email, "
                "and choose a password of at least 8 characters.",
                "error"
            )
            return redirect(url_for("register"))

        existing_user = User.query.filter(
            (User.email == email) | (User.usn == usn)
        ).first()

        if existing_user:

            if (
                existing_user.email != email
                or existing_user.usn != usn
            ):
                flash(
                    "That email or USN is already registered.",
                    "error"
                )
                return redirect(url_for("register"))

            if existing_user.verified:
                flash(
                    "Account already exists. Please login.",
                    "error"
                )
                return redirect(url_for("login"))

            existing_user.name = name
            existing_user.password_hash = generate_password_hash(password)
            existing_user.verified = True

            db.session.commit()
            login_user(existing_user)

            flash(
                "Registration successful! Welcome to SmartFind.",
                "success"
            )

            return redirect(url_for("dashboard"))

        user = User(
            name=name,
            usn=usn,
            email=email,
            password_hash=generate_password_hash(password),
            verified=True
        )

        db.session.add(user)
        db.session.commit()

        login_user(user)

        flash(
            "Registration successful! Welcome to SmartFind.",
            "success"
        )

        return redirect(url_for("dashboard"))

    return render_template("register.html")


# --------------------------------------------------
# LOGIN
# --------------------------------------------------

@app.route("/login", methods=["GET", "POST"])
def login():

    if request.method == "POST":

        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        user = User.query.filter_by(email=email).first()

        if (
            user
            and user.verified
            and check_password_hash(user.password_hash, password)
        ):
            login_user(user)
            return redirect(url_for("dashboard"))

        flash(
            "Login failed. Check your email and password.",
            "error"
        )

    return render_template("login.html")


# --------------------------------------------------
# LOGOUT
# --------------------------------------------------

@app.route("/logout")
@login_required
def logout():

    logout_user()

    return redirect(url_for("index"))


# --------------------------------------------------
# DASHBOARD
# --------------------------------------------------

@app.route("/dashboard")
@login_required
def dashboard():

    lost = Item.query.filter_by(
        kind="LOST",
        status="ACTIVE"
    ).order_by(Item.created_at.desc()).all()

    found = Item.query.filter_by(
        kind="FOUND",
        status="ACTIVE"
    ).order_by(Item.created_at.desc()).all()

    return render_template(
        "dashboard.html",
        lost=lost,
        found=found
    )


# --------------------------------------------------
# REPORT LOST OR FOUND ITEM
# --------------------------------------------------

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

        if (
            not all([
                title,
                category,
                description,
                location,
                item_date,
                photo
            ])
            or not photo.filename
            or not allowed_image(photo.filename)
        ):
            flash(
                "Complete every field and upload a JPG, PNG or WEBP image "
                "(max 5 MB).",
                "error"
            )

            return redirect(url_for("report", kind=kind.lower()))

        if os.getenv("CLOUDINARY_URL"):

            if cloudinary is None:
                raise RuntimeError(
                    "Cloudinary SDK is missing. Install requirements.txt again."
                )

            result = cloudinary.uploader.upload(
                photo,
                folder="smartfind_bmsce",
                resource_type="image",
                allowed_formats=["jpg", "jpeg", "png", "webp"],
                transformation=[
                    {
                        "width": 1600,
                        "height": 1600,
                        "crop": "limit"
                    }
                ]
            )

            image_value = result["secure_url"]

        else:

            if os.getenv("RENDER"):
                flash(
                    "Photo storage is not configured yet. "
                    "Please contact the administrator.",
                    "error"
                )

                return redirect(url_for("report", kind=kind.lower()))

            filename = secure_filename(
                f"{current_user.id}_{secrets.token_hex(8)}_{photo.filename}"
            )

            photo.save(
                os.path.join(app.config["UPLOAD_FOLDER"], filename)
            )

            image_value = filename

        item = Item(
            owner_id=current_user.id,
            kind=kind,
            title=title,
            category=category,
            description=description,
            location=location,
            item_date=item_date,
            image=image_value
        )

        db.session.add(item)
        db.session.commit()

        flash(
            "Your report is now visible to all verified BMSCE students.",
            "success"
        )

        return redirect(url_for("dashboard"))

    return render_template("report.html", kind=kind)


# --------------------------------------------------
# ITEM DETAILS
# --------------------------------------------------

@app.route("/item/<int:item_id>")
@login_required
def item_detail(item_id):

    item = db.session.get(Item, item_id) or abort(404)

    return render_template("item.html", item=item)


# --------------------------------------------------
# ML MATCH SUGGESTIONS
# --------------------------------------------------

@app.route("/matches")
@login_required
def matches():

    my_items = Item.query.filter_by(
        owner_id=current_user.id,
        status="ACTIVE"
    ).all()

    suggestions = []
    checked_pairs = set()

    for own_item in my_items:

        opposite_kind = (
            "FOUND" if own_item.kind == "LOST" else "LOST"
        )

        candidates = Item.query.filter_by(
            kind=opposite_kind,
            status="ACTIVE"
        ).filter(
            Item.owner_id != current_user.id
        ).all()

        results = find_item_matches(own_item, candidates)

        for result in results:

            pair_key = tuple(sorted([
                result["lost_item"].id,
                result["found_item"].id
            ]))

            if pair_key not in checked_pairs:
                checked_pairs.add(pair_key)
                suggestions.append(result)

    suggestions.sort(
        key=lambda result: result["similarity"],
        reverse=True
    )

    return render_template(
        "matches.html",
        matches=suggestions
    )


# --------------------------------------------------
# CONTACT ITEM OWNER
# --------------------------------------------------

@app.route("/contact/<int:item_id>", methods=["POST"])
@login_required
def contact(item_id):

    item = db.session.get(Item, item_id) or abort(404)

    if item.owner_id == current_user.id:
        flash(
            "You cannot message yourself about your own report.",
            "error"
        )

        return redirect(url_for("item_detail", item_id=item.id))

    first_message = request.form.get("message", "").strip()

    if not first_message:
        flash("Write a message first.", "error")
        return redirect(url_for("item_detail", item_id=item.id))

    message = Message(
        item_id=item.id,
        sender_id=current_user.id,
        recipient_id=item.owner_id,
        body=first_message
    )

    db.session.add(message)
    db.session.commit()

    return redirect(
        url_for(
            "chat",
            item_id=item.id,
            other_id=item.owner_id
        )
    )


# --------------------------------------------------
# PRIVATE CHAT
# --------------------------------------------------

@app.route(
    "/chat/<int:item_id>/<int:other_id>",
    methods=["GET", "POST"]
)
@login_required
def chat(item_id, other_id):

    item = db.session.get(Item, item_id) or abort(404)

    if other_id == current_user.id:
        abort(403)

    other = db.session.get(User, other_id) or abort(404)

    participant_pair = Message.query.filter_by(
        item_id=item.id
    ).filter(
        (
            (Message.sender_id == current_user.id)
            & (Message.recipient_id == other.id)
        )
        |
        (
            (Message.sender_id == other.id)
            & (Message.recipient_id == current_user.id)
        )
    ).first()

    if (
        (
            current_user.id != item.owner_id
            and other.id != item.owner_id
        )
        or participant_pair is None
    ):
        abort(403)

    if request.method == "POST":

        body = request.form.get("body", "").strip()

        if body:

            new_message = Message(
                item_id=item.id,
                sender_id=current_user.id,
                recipient_id=other.id,
                body=body
            )

            db.session.add(new_message)
            db.session.commit()

        return redirect(
            url_for(
                "chat",
                item_id=item.id,
                other_id=other.id
            )
        )

    messages = Message.query.filter_by(
        item_id=item.id
    ).filter(
        (
            (Message.sender_id == current_user.id)
            & (Message.recipient_id == other.id)
        )
        |
        (
            (Message.sender_id == other.id)
            & (Message.recipient_id == current_user.id)
        )
    ).order_by(
        Message.created_at.asc()
    ).all()

    return render_template(
        "chat.html",
        item=item,
        other=other,
        messages=messages
    )


# --------------------------------------------------
# MY REPORTS
# --------------------------------------------------

@app.route("/my-reports")
@login_required
def my_reports():

    items = Item.query.filter_by(
        owner_id=current_user.id
    ).order_by(
        Item.created_at.desc()
    ).all()

    return render_template("my_reports.html", items=items)


# --------------------------------------------------
# UPDATE REPORT STATUS
# --------------------------------------------------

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


# --------------------------------------------------
# DELETE REPORT
# --------------------------------------------------

@app.route("/item/<int:item_id>/delete", methods=["POST"])
@login_required
def delete_item(item_id):

    item = db.session.get(Item, item_id) or abort(404)

    if item.owner_id != current_user.id:
        abort(403)

    Message.query.filter_by(
        item_id=item.id
    ).delete(synchronize_session=False)

    db.session.delete(item)
    db.session.commit()

    flash(
        "Your report has been deleted successfully.",
        "success"
    )

    return redirect(url_for("my_reports"))


# --------------------------------------------------
# INBOX
# --------------------------------------------------

@app.route("/inbox")
@login_required
def inbox():

    msgs = Message.query.filter(
        (Message.sender_id == current_user.id)
        |
        (Message.recipient_id == current_user.id)
    ).order_by(
        Message.created_at.desc()
    ).all()

    conversations = {}

    for message in msgs:

        other = (
            message.recipient
            if message.sender_id == current_user.id
            else message.sender
        )

        key = (message.item_id, other.id)

        conversations.setdefault(
            key,
            {
                "item": message.item,
                "other": other,
                "latest": message
            }
        )

    return render_template(
        "inbox.html",
        conversations=list(conversations.values())
    )


# --------------------------------------------------
# FOOTER YEAR
# --------------------------------------------------

@app.context_processor
def inject_now():

    return {
        "year": datetime.utcnow().year
    }


# --------------------------------------------------
# CREATE DATABASE TABLES
# --------------------------------------------------

with app.app_context():
    db.create_all()


# --------------------------------------------------
# RUN APPLICATION
# --------------------------------------------------

if __name__ == "__main__":

    app.run(
        host="0.0.0.0",
        port=int(os.getenv("PORT", "5000")),
        debug=os.getenv("FLASK_DEBUG", "0") == "1"
    )
