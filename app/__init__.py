"""CampusFind AI — application factory."""
from __future__ import annotations

import logging
import os
from datetime import datetime, timezone

from flask import Flask, jsonify, render_template, request
from flask_login import current_user
from flask_wtf.csrf import CSRFError

from config import CONFIGS

from .ai import model_registry
from .database import connection as db
from .extensions import csrf, limiter, login_manager


def create_app(config_name: str | None = None, overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    cfg = CONFIGS[config_name or os.environ.get("CAMPUSFIND_ENV", "development")]
    app.config.from_object(cfg)
    if overrides:
        app.config.update(overrides)

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for path in (app.config["INSTANCE_DIR"], app.config["UPLOAD_DIR"] / "items", app.config["UPLOAD_DIR"] / "avatars"):
        os.makedirs(path, exist_ok=True)

    db.init_app(app)
    login_manager.init_app(app)
    csrf.init_app(app)
    limiter.init_app(app)

    from .services import auth_service  # noqa: F401  (registers user_loader)

    _register_blueprints(app)
    _register_template_helpers(app)
    _register_error_handlers(app)
    _register_security_headers(app)

    from .cli import register_cli, bootstrap_database

    register_cli(app)
    with app.app_context():
        bootstrap_database()
        if os.environ.get("SEED_DEMO_ON_BOOT") == "1":
            from .database.connection import query_value
            if query_value("SELECT COUNT(*) FROM items", default=0) == 0:
                from .demo_seed import run_seed
                run_seed(reset=False)

    model_registry.configure(app.config["MODEL_CACHE_DIR"], app.config["TEXT_MODEL_NAME"], app.config["AI_ENABLED"])
    if app.config.get("AI_WARMUP") and app.config["AI_ENABLED"] and not app.testing:
        model_registry.warm_up_async()
    return app


def _register_blueprints(app: Flask) -> None:
    from .routes.admin import bp as admin_bp
    from .routes.assistant import bp as assistant_bp
    from .routes.auth import bp as auth_bp
    from .routes.claims import bp as claims_bp
    from .routes.items import bp as items_bp
    from .routes.map import bp as map_bp
    from .routes.matches import bp as matches_bp
    from .routes.notifications import bp as notifications_bp
    from .routes.public import bp as public_bp
    from .routes.student import bp as student_bp
    from .routes.uploads import bp as uploads_bp

    for bp in (public_bp, auth_bp, student_bp, items_bp, matches_bp, claims_bp, map_bp, assistant_bp,
               notifications_bp, uploads_bp, admin_bp):
        app.register_blueprint(bp)


def _register_template_helpers(app: Flask) -> None:
    from .services import reference_data

    app.jinja_env.globals["category_icon"] = reference_data.category_icon

    @app.context_processor
    def inject_globals():
        unread = 0
        if current_user.is_authenticated:
            from .database.repositories import misc

            unread = misc.unread_count(current_user.id)
        return {
            "APP_NAME": app.config["APP_NAME"],
            "UNIVERSITY_NAME": app.config["UNIVERSITY_NAME"],
            "CATEGORIES": reference_data.categories(),
            "category_icon": reference_data.category_icon,
            "unread_notifications": unread,
            "poll_seconds": app.config["NOTIFICATION_POLL_SECONDS"],
            "current_year": datetime.now().year,
        }

    @app.template_filter("pct")
    def pct(value, digits: int = 0):
        if value is None:
            return "—"
        return f"{float(value) * 100:.{digits}f}%"

    @app.template_filter("datefmt")
    def datefmt(value, fmt: str = "%d %b %Y"):
        if not value:
            return "—"
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return value
        return dt.strftime(fmt)

    @app.template_filter("timeago")
    def timeago(value):
        if not value:
            return ""
        try:
            dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        except ValueError:
            return value
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        secs = int((datetime.now(timezone.utc) - dt).total_seconds())
        for unit, size in (("year", 31536000), ("month", 2592000), ("week", 604800), ("day", 86400),
                           ("hour", 3600), ("minute", 60)):
            if secs >= size:
                n = secs // size
                return f"{n} {unit}{'s' if n > 1 else ''} ago"
        return "just now"

    @app.template_filter("score_class")
    def score_class(value):
        if value is None:
            return "muted"
        v = float(value)
        return "high" if v >= 0.75 else "mid" if v >= 0.6 else "low"


def _register_error_handlers(app: Flask) -> None:
    def wants_json() -> bool:
        return request.path.startswith("/api/") or request.accept_mimetypes.best == "application/json"

    def render_error(code: int, title: str, message: str):
        if wants_json():
            return jsonify(error=title, message=message), code
        return render_template("errors/error.html", code=code, title=title, message=message), code

    @app.errorhandler(400)
    def bad_request(_e):
        return render_error(400, "Bad request", "The request could not be processed.")

    @app.errorhandler(403)
    def forbidden(_e):
        return render_error(403, "Access denied", "You don't have permission to view this page.")

    @app.errorhandler(404)
    def not_found(_e):
        return render_error(404, "Page not found", "The page you're looking for doesn't exist or was moved.")

    @app.errorhandler(413)
    def too_large(_e):
        return render_error(413, "File too large", "Uploads are limited to 5 MB.")

    @app.errorhandler(429)
    def rate_limited(_e):
        return render_error(429, "Too many requests", "Please slow down and try again in a minute.")

    @app.errorhandler(CSRFError)
    def csrf_error(_e):
        return render_error(400, "Session expired", "Your form session expired. Please go back and try again.")

    @app.errorhandler(500)
    def server_error(_e):
        return render_error(500, "Something went wrong", "An unexpected error occurred. Please try again.")


def _register_security_headers(app: Flask) -> None:
    csp = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline'; "
        "img-src 'self' data: blob: https://*.tile.openstreetmap.org; "
        "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )

    @app.after_request
    def set_headers(resp):
        resp.headers.setdefault("Content-Security-Policy", csp)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=(self)")
        if current_user.is_authenticated:
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp
