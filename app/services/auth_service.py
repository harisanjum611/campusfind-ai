"""Authentication & authorization helpers."""
from __future__ import annotations

from functools import wraps

from flask import abort, flash, redirect, request, url_for
from flask_login import UserMixin, current_user
from werkzeug.security import check_password_hash, generate_password_hash

from ..database.repositories import users as users_repo
from ..extensions import login_manager

# Dummy hash used to equalise timing when an email does not exist.
_DUMMY_HASH = generate_password_hash("campusfind-timing-equaliser")


class AuthUser(UserMixin):
    """Lightweight session user built from a DB row (never holds the password hash)."""

    def __init__(self, row):
        self.id = row["id"]
        self.full_name = row["full_name"]
        self.email = row["email"]
        self.role = row["role"]
        self.student_id = row["student_id"]
        self.department = row["department"]
        self.avatar_path = row["avatar_path"]
        self.total_points = row["total_points"]
        self._active = bool(row["is_active"])

    @property
    def is_active(self) -> bool:  # Flask-Login: suspended users can't log in
        return self._active

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"

    @property
    def first_name(self) -> str:
        return self.full_name.split()[0] if self.full_name else ""

    @property
    def initials(self) -> str:
        parts = [p for p in self.full_name.split() if p]
        return "".join(p[0] for p in parts[:2]).upper() or "?"


@login_manager.user_loader
def load_user(user_id: str):
    try:
        row = users_repo.get_by_id(int(user_id))
    except (TypeError, ValueError):
        return None
    return AuthUser(row) if row else None


def hash_password(password: str) -> str:
    return generate_password_hash(password, method="scrypt")


def authenticate(email: str, password: str):
    """Return the user row if credentials are valid, else None. Constant-ish time."""
    row = users_repo.get_auth_by_email(email.strip())
    if row is None:
        check_password_hash(_DUMMY_HASH, password)
        return None
    if not check_password_hash(row["password_hash"], password):
        return None
    return row


def verify_password(user_id: int, password: str) -> bool:
    stored = users_repo.get_password_hash(user_id)
    return bool(stored and check_password_hash(stored, password))


# ---------------------------------------------------------------------------
# Decorators
# ---------------------------------------------------------------------------
def role_required(*roles: str):
    def decorator(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if not current_user.is_authenticated:
                return redirect(url_for("auth.login", next=request.full_path))
            if current_user.role not in roles:
                abort(403)
            return view(*args, **kwargs)

        return wrapped

    return decorator


admin_required = role_required("admin")
student_required = role_required("student")


def anonymous_only(view):
    @wraps(view)
    def wrapped(*args, **kwargs):
        if current_user.is_authenticated:
            flash("You're already signed in.", "info")
            return redirect(home_url_for(current_user))
        return view(*args, **kwargs)

    return wrapped


def home_url_for(user) -> str:
    return url_for("admin.dashboard") if getattr(user, "role", None) == "admin" else url_for("student.dashboard")
