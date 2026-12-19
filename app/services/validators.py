"""Input validation helpers (server-side; never trust the browser)."""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from email_validator import EmailNotValidError, validate_email
from flask import current_app

from . import reference_data

NAME_RE = re.compile(r"^[A-Za-z\u00C0-\u024F][A-Za-z\u00C0-\u024F .'\-]{1,99}$")
STUDENT_ID_RE = re.compile(r"^[A-Za-z0-9\-/]{3,30}$")
PHONE_RE = re.compile(r"^[0-9+()\-\s]{6,20}$")


class ValidationError(ValueError):
    def __init__(self, errors: dict[str, str]):
        super().__init__("; ".join(errors.values()))
        self.errors = errors


def clean(value: str | None, max_len: int | None = None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", value)  # strip control chars
    if max_len:
        value = value[:max_len]
    return value or None


def validate_email_address(email: str | None) -> str:
    if not email:
        raise ValidationError({"email": "Email is required."})
    try:
        normalized = validate_email(email.strip(), check_deliverability=False).normalized.lower()
    except EmailNotValidError as exc:
        raise ValidationError({"email": str(exc)}) from exc
    allowed = current_app.config.get("ALLOWED_EMAIL_DOMAINS") or []
    if allowed and normalized.split("@", 1)[1] not in allowed:
        raise ValidationError({"email": "Please use your university email address (" +
                               ", ".join("@" + d for d in allowed) + ")."})
    return normalized


def password_problems(password: str | None) -> str | None:
    if not password or len(password) < 8:
        return "Password must be at least 8 characters."
    if len(password) > 128:
        return "Password is too long."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain both letters and numbers."
    return None


def validate_registration(form) -> dict:
    errors: dict[str, str] = {}
    data = {
        "full_name": clean(form.get("full_name"), 100),
        "student_id": clean(form.get("student_id"), 30),
        "department": clean(form.get("department"), 100),
        "phone": clean(form.get("phone"), 20),
    }
    if not data["full_name"] or not NAME_RE.match(data["full_name"]):
        errors["full_name"] = "Enter your full name (letters, spaces, . ' - only)."
    if not data["student_id"] or not STUDENT_ID_RE.match(data["student_id"]):
        errors["student_id"] = "Enter a valid student ID (3–30 letters, digits, - or /)."
    if data["phone"] and not PHONE_RE.match(data["phone"]):
        errors["phone"] = "Enter a valid phone number."
    try:
        data["email"] = validate_email_address(form.get("email"))
    except ValidationError as exc:
        errors.update(exc.errors)
    pw = form.get("password") or ""
    problem = password_problems(pw)
    if problem:
        errors["password"] = problem
    elif pw != (form.get("confirm_password") or ""):
        errors["confirm_password"] = "Passwords do not match."
    data["password"] = pw
    if errors:
        raise ValidationError(errors)
    return data


def validate_profile(form) -> dict:
    errors = {}
    data = {
        "full_name": clean(form.get("full_name"), 100),
        "department": clean(form.get("department"), 100),
        "phone": clean(form.get("phone"), 20),
        "bio": clean(form.get("bio"), 500),
    }
    if not data["full_name"] or not NAME_RE.match(data["full_name"]):
        errors["full_name"] = "Enter your full name."
    if data["phone"] and not PHONE_RE.match(data["phone"]):
        errors["phone"] = "Enter a valid phone number."
    if errors:
        raise ValidationError(errors)
    return data


def parse_float(value, lo: float, hi: float) -> float | None:
    if value in (None, ""):
        return None
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return f if lo <= f <= hi else None


def parse_int(value, default: int | None = None, lo: int | None = None, hi: int | None = None):
    try:
        i = int(value)
    except (TypeError, ValueError):
        return default
    if lo is not None and i < lo:
        return default
    if hi is not None and i > hi:
        return default
    return i


def validate_item(form, item_type: str, valid_location_ids: set[int]) -> dict:
    errors: dict[str, str] = {}
    data = {
        "title": clean(form.get("title"), 120),
        "description": clean(form.get("description"), 2000),
        "category": clean(form.get("category"), 50),
        "color": clean(form.get("color"), 40),
        "brand": clean(form.get("brand"), 60),
        "location_detail": clean(form.get("location_detail"), 200),
        "private_details": clean(form.get("private_details"), 1000),
        "event_date": clean(form.get("event_date"), 10),
    }
    if not data["title"] or len(data["title"]) < 3:
        errors["title"] = "Title must be at least 3 characters."
    if not data["description"] or len(data["description"]) < 10:
        errors["description"] = "Please describe the item in at least 10 characters."
    if not reference_data.is_valid_category(data["category"]):
        errors["category"] = "Choose a valid category."
    loc = parse_int(form.get("location_id"))
    if loc is not None and loc not in valid_location_ids:
        errors["location_id"] = "Choose a valid campus location."
    data["location_id"] = loc
    lat = parse_float(form.get("latitude"), -90, 90)
    lng = parse_float(form.get("longitude"), -180, 180)
    if (lat is None) != (lng is None):
        lat = lng = None
    data["latitude"], data["longitude"] = lat, lng
    if data["location_id"] is None and lat is None:
        errors["location_id"] = "Select a campus location or drop a pin on the map."
    try:
        d = datetime.strptime(data["event_date"] or "", "%Y-%m-%d").date()
        if d > date.today() + timedelta(days=1):
            errors["event_date"] = "Date cannot be in the future."
        elif d < date.today() - timedelta(days=365):
            errors["event_date"] = "Date must be within the last year."
    except ValueError:
        errors["event_date"] = "Enter a valid date."
    if item_type == "lost":
        data["private_details"] = None  # hidden details are a finder-side feature
    if errors:
        raise ValidationError(errors)
    return data


def validate_claim(form) -> dict:
    data = {
        "identifying_details": clean(form.get("identifying_details"), 2000),
        "unique_marks": clean(form.get("unique_marks"), 1000),
        "contents_description": clean(form.get("contents_description"), 1000),
        "proof_note": clean(form.get("proof_note"), 1000),
    }
    errors = {}
    if not data["identifying_details"] or len(data["identifying_details"]) < 20:
        errors["identifying_details"] = "Describe identifying details in at least 20 characters."
    if errors:
        raise ValidationError(errors)
    return data
