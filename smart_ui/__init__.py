"""Opt-in presentation layer for the SmartFind Flask project. No schema changes."""

import re
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from flask import request, url_for, send_from_directory, flash, redirect
from flask_login import current_user
from jinja2 import ChoiceLoader, FileSystemLoader

ROOT = Path(__file__).resolve().parent
CATEGORIES = (
    "ID Card",
    "Electronics",
    "Bag",
    "Books & Notes",
    "Keys",
    "Wallet",
    "Bottle",
    "Clothing",
    "Accessories",
    "Other",
)
IST = timezone(timedelta(hours=5, minutes=30))
SKIP = set(
    "the and for with lost found from near some item missing have this that bmsce block floor campus".split()
)


def words(value):
    return set(re.findall(r"[a-z0-9]{3,}", value.lower())) - SKIP


def reasons(item, c):
    hints = []
    if words(item.title) & words(c.title):
        hints.append("Similar title")
    if item.category == c.category:
        hints.append("Same category")
    if words(item.location) & words(c.location):
        hints.append("Similar location")
    try:
        if (
            abs(
                (
                    date.fromisoformat(item.item_date) - date.fromisoformat(c.item_date)
                ).days
            )
            <= 7
        ):
            hints.append("Within a week")
    except (ValueError, TypeError):
        pass
    return " · ".join(hints) or "Similar report text"


def install(app):
    if "smart_ui" in app.extensions:
        return
    app.extensions["smart_ui"] = True
    app.jinja_loader = ChoiceLoader(
        [FileSystemLoader(str(ROOT / "templates")), app.jinja_loader]
    )
    app.jinja_env.cache.clear()

    @app.get("/smart-assets/<path:filename>")
    def smart_asset(filename):
        return send_from_directory(ROOT / "assets", filename)

    def asset(name):
        return url_for("smart_asset", filename=name)

    @app.template_filter("sf_date")
    def short_date(value):
        try:
            return date.fromisoformat(str(value)).strftime("%d %b %Y")
        except ValueError:
            return value

    @app.template_filter("sf_time")
    def local_time(value):
        return (
            value.replace(tzinfo=timezone.utc)
            .astimezone(IST)
            .strftime("%d %b, %I:%M %p")
        )

    @app.before_request
    def validate_form():
        if request.method == "POST" and request.endpoint == "register":
            usn = request.form.get("usn", "").strip()
            if not re.fullmatch(r"[A-Za-z0-9]{6,30}", usn) or not re.search(
                "[0-9]", usn
            ):
                flash(
                    "Use your student ID with 6–30 letters and digits, including at least one digit.",
                    "error",
                )
                return redirect(url_for("register"))
            if not re.fullmatch(
                r"[a-z0-9._%+-]+@bmsce\.ac\.in",
                request.form.get("email", "").strip(),
                re.I,
            ):
                flash("Use your @bmsce.ac.in email.", "error")
                return redirect(url_for("register"))
        if (
            request.method == "POST"
            and request.endpoint == "report"
            and current_user.is_authenticated
        ):
            try:
                day = date.fromisoformat(request.form.get("item_date", ""))
                if (
                    day > datetime.now(IST).date()
                    or request.form.get("category") not in CATEGORIES
                ):
                    raise ValueError
            except ValueError:
                flash("Choose a category and a date up to today.", "error")
                return redirect(request.path)

    @app.context_processor
    def ui_data():
        return dict(
            asset=asset,
            categories=CATEGORIES,
            today=datetime.now(IST).date().isoformat(),
            delete_view="delete_item",
        )
