"""Application configuration for CampusFind AI.

Values can be overridden through environment variables or a local ``.env`` file.
Secrets are never hardcoded: if SECRET_KEY is not provided, a random key is
generated once and stored in ``instance/secret_key`` (which is git-ignored).
"""
from __future__ import annotations

import os
import secrets
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")


def _env_bool(name: str, default: bool) -> bool:
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def _load_or_create_secret(instance_dir: Path) -> str:
    env_key = os.environ.get("SECRET_KEY")
    if env_key:
        return env_key
    instance_dir.mkdir(parents=True, exist_ok=True)
    key_file = instance_dir / "secret_key"
    if key_file.exists():
        return key_file.read_text().strip()
    key = secrets.token_hex(32)
    key_file.write_text(key)
    try:
        key_file.chmod(0o600)
    except OSError:  # pragma: no cover - Windows
        pass
    return key


class Config:
    APP_NAME = "CampusFind AI"
    UNIVERSITY_NAME = os.environ.get("UNIVERSITY_NAME", "Your University")

    INSTANCE_DIR = Path(os.environ.get("INSTANCE_DIR", BASE_DIR / "instance"))
    DATABASE = Path(os.environ.get("DATABASE_PATH", INSTANCE_DIR / "campusfind.db"))
    UPLOAD_DIR = INSTANCE_DIR / "uploads"
    MODEL_CACHE_DIR = Path(os.environ.get("MODEL_CACHE_DIR", INSTANCE_DIR / "models"))
    DATA_DIR = BASE_DIR / "app" / "data"

    SECRET_KEY = _load_or_create_secret(INSTANCE_DIR)

    # --- Sessions / security -------------------------------------------------
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", False)
    REMEMBER_COOKIE_HTTPONLY = True
    REMEMBER_COOKIE_SAMESITE = "Lax"
    PERMANENT_SESSION_LIFETIME = timedelta(hours=8)
    WTF_CSRF_TIME_LIMIT = None
    RATELIMIT_STORAGE_URI = "memory://"
    RATELIMIT_HEADERS_ENABLED = True

    # Comma separated, e.g. "uni.edu,student.uni.edu". Empty = any domain allowed.
    ALLOWED_EMAIL_DOMAINS = [
        d.strip().lower().lstrip("@")
        for d in os.environ.get("ALLOWED_EMAIL_DOMAINS", "").split(",")
        if d.strip()
    ]

    # --- Uploads ---------------------------------------------------------------
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024  # 5 MB per request
    ALLOWED_IMAGE_EXTENSIONS = {"jpg", "jpeg", "png", "webp"}
    ALLOWED_IMAGE_FORMATS = {"JPEG", "PNG", "WEBP"}
    MAX_IMAGE_DIMENSION = 1600  # px, longest side after re-encoding

    # --- AI matching -----------------------------------------------------------
    AI_ENABLED = _env_bool("AI_ENABLED", True)
    AI_WARMUP = _env_bool("AI_WARMUP", True)
    TEXT_MODEL_NAME = os.environ.get("TEXT_MODEL_NAME", "sentence-transformers/all-MiniLM-L6-v2")
    IMAGE_MODEL_NAME = "mobilenet_v2_imagenet_avgpool"

    MATCH_WEIGHTS = {"text": 0.45, "image": 0.30, "category": 0.15, "location": 0.10}
    MATCH_THRESHOLD = float(os.environ.get("MATCH_THRESHOLD", 0.50))
    MATCH_NOTIFY_THRESHOLD = float(os.environ.get("MATCH_NOTIFY_THRESHOLD", 0.60))
    MATCH_TOP_K = 10
    LOCATION_DECAY_METERS = 300.0
    # A found item dated more than N days before the loss date is not a candidate.
    MATCH_DATE_TOLERANCE_DAYS = 2

    # Linear calibration of raw cosine similarity -> [0, 1]:
    #     calibrated = clip((raw - floor) / (ceiling - floor), 0, 1)
    # Values were measured with scripts/calibrate.py on labelled sample pairs.
    CALIBRATION = {
        "text": {"floor": 0.15, "ceiling": 0.80},
        "image": {"floor": 0.40, "ceiling": 0.90},
    }

    # --- Notifications / rewards ----------------------------------------------
    NOTIFICATION_POLL_SECONDS = 15
    REWARD_POINTS = {"found_report": 10, "item_returned": 50, "helpful_contribution": 10}

    # --- Optional LLM (disabled by default) ----------------------------------
    LLM_PROVIDER = os.environ.get("LLM_PROVIDER", "").strip().lower()  # e.g. "openai"
    LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
    LLM_MODEL = os.environ.get("LLM_MODEL", "")


class DevelopmentConfig(Config):
    DEBUG = True


class ProductionConfig(Config):
    DEBUG = False
    SESSION_COOKIE_SECURE = _env_bool("SESSION_COOKIE_SECURE", True)


class TestingConfig(Config):
    TESTING = True
    WTF_CSRF_ENABLED = False
    RATELIMIT_ENABLED = False
    AI_WARMUP = False
    SECRET_KEY = "test-secret-key"


CONFIGS = {
    "development": DevelopmentConfig,
    "production": ProductionConfig,
    "testing": TestingConfig,
}
