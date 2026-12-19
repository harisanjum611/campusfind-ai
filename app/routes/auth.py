"""Public pages and authentication routes."""
from __future__ import annotations

from urllib.parse import urlparse

from flask import Blueprint, flash, redirect, render_template, request, session, url_for
from flask_login import current_user, login_required, login_user, logout_user

from ..database.repositories import analytics
from ..database.repositories import users as users_repo
from ..extensions import limiter
from ..services import auth_service, validators
from ..services.auth_service import AuthUser, anonymous_only, home_url_for

public_bp = Blueprint("public", __name__)
auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


@public_bp.route("/")
def landing():
    stats = analytics.kpis()
    return render_template("public/landing.html", stats=stats)


def _safe_next(target: str | None) -> str | None:
    """Only allow relative redirects to this site (prevents open redirects)."""
    if not target:
        return None
    parsed = urlparse(target)
    if parsed.scheme or parsed.netloc or not target.startswith("/") or target.startswith("//"):
        return None
    return target


@auth_bp.route("/register", methods=["GET", "POST"])
@anonymous_only
@limiter.limit("10 per hour", methods=["POST"])
def register():
    errors, form = {}, {}
    if request.method == "POST":
        form = request.form
        try:
            data = validators.validate_registration(form)
            if users_repo.email_exists(data["email"]):
                raise validators.ValidationError({"email": "An account with this email already exists."})
            if users_repo.student_id_exists(data["student_id"]):
                raise validators.ValidationError({"student_id": "This student ID is already registered."})
            user_id = users_repo.create(
                data["full_name"], data["email"], auth_service.hash_password(data["password"]), "student",
                data["student_id"], data["department"], data["phone"],
            )
            session.clear()
            login_user(AuthUser(users_repo.get_by_id(user_id)))
            users_repo.touch_login(user_id)
            flash(f"Welcome to CampusFind AI, {data['full_name'].split()[0]}!", "success")
            return redirect(url_for("student.dashboard"))
        except validators.ValidationError as exc:
            errors = exc.errors
    return render_template("auth/register.html", errors=errors, form=form)


@auth_bp.route("/login", methods=["GET", "POST"])
@anonymous_only
@limiter.limit("10 per minute", methods=["POST"])
def login():
    error = None
    email = ""
    if request.method == "POST":
        email = (request.form.get("email") or "").strip()[:254]
        password = request.form.get("password") or ""
        row = auth_service.authenticate(email, password) if email and password else None
        if row is None:
            error = "Invalid email or password."
        elif not row["is_active"]:
            error = "This account has been suspended. Please contact the Lost & Found office."
        else:
            session.clear()  # prevent session fixation
            user = AuthUser(row)
            login_user(user, remember=bool(request.form.get("remember")))
            session.permanent = True
            users_repo.touch_login(user.id)
            flash(f"Welcome back, {user.first_name}!", "success")
            return redirect(_safe_next(request.args.get("next")) or home_url_for(user))
    return render_template("auth/login.html", error=error, email=email)


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    logout_user()
    session.clear()
    flash("You have been signed out.", "info")
    return redirect(url_for("public.landing"))


@auth_bp.route("/whoami")
@login_required
def whoami():
    return {"id": current_user.id, "role": current_user.role}

bp = auth_bp
