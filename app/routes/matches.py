"""AI match views for students."""
from __future__ import annotations

import json

from flask import Blueprint, abort, current_app, flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from ..database.repositories import claims as claims_repo
from ..database.repositories import matches as matches_repo
from ..services import matching_service

bp = Blueprint("matches", __name__, url_prefix="/matches")


def _can_view(match) -> bool:
    return current_user.is_admin or current_user.id in (match["lost_user_id"], match["found_user_id"])


@bp.route("/")
@login_required
def index():
    if current_user.is_admin:
        return redirect(url_for("admin.matches"))
    return render_template("matches/index.html",
                           as_owner=matches_repo.for_owner(current_user.id),
                           as_finder=matches_repo.for_finder(current_user.id))


@bp.route("/<int:match_id>")
@login_required
def detail(match_id):
    match = matches_repo.get(match_id)
    if match is None:
        abort(404)
    if not _can_view(match):
        abort(403)
    components = json.loads(match["components_used"] or "{}")
    raw = json.loads(match["raw_scores"] or "{}")
    is_owner = match["lost_user_id"] == current_user.id
    pending = claims_repo.pending_for_item_and_user(match["found_item_id"], current_user.id) if is_owner else None
    return render_template("matches/detail.html", match=match, components=components, raw=raw,
                           is_owner=is_owner, pending_claim=pending,
                           weights=current_app.config["MATCH_WEIGHTS"])


@bp.route("/<int:match_id>/dismiss", methods=["POST"])
@login_required
def dismiss(match_id):
    match = matches_repo.get(match_id)
    if match is None:
        abort(404)
    if not (current_user.is_admin or match["lost_user_id"] == current_user.id):
        abort(403)
    matches_repo.set_status(match_id, "dismissed", current_user.id)
    matching_service.refresh_item_status(match["lost_item_id"])
    matching_service.refresh_item_status(match["found_item_id"])
    flash("Match dismissed. It won't be suggested again.", "info")
    return redirect(url_for("matches.index"))
