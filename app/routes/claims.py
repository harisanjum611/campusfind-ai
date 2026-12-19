"""Ownership claim routes (student side)."""
from __future__ import annotations

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for

from flask_login import current_user

from ..database.repositories import claims as claims_repo
from ..database.repositories import items as items_repo
from ..services import claim_service, validators
from ..services.auth_service import student_required
from ..services.validators import parse_int

bp = Blueprint("claims", __name__)


@bp.route("/items/<int:item_id>/claim", methods=["GET", "POST"])
@student_required
def submit(item_id):
    item = items_repo.get(item_id)
    if item is None or item["type"] != "found":
        abort(404)
    match_id = parse_int(request.values.get("match"))
    errors, form = {}, {}
    if request.method == "POST":
        form = request.form
        try:
            claim_service.submit(item_id, current_user, request.form, match_id)
            flash("Claim submitted securely. An administrator will verify your answers.", "success")
            return redirect(url_for("claims.my_claims"))
        except claim_service.ClaimError as exc:
            flash(str(exc), "error")
            return redirect(url_for("items.detail", item_id=item_id))
        except validators.ValidationError as exc:
            errors = exc.errors
    return render_template("claims/submit.html", item=item, errors=errors, form=form, match_id=match_id)


@bp.route("/claims")
@student_required
def my_claims():
    return render_template("claims/my_claims.html", claims=claims_repo.for_claimant(current_user.id))


@bp.route("/claims/<int:claim_id>/cancel", methods=["POST"])
@student_required
def cancel(claim_id):
    try:
        claim_service.cancel(claim_id, current_user)
        flash("Claim cancelled.", "info")
    except claim_service.ClaimError as exc:
        flash(str(exc), "error")
    return redirect(url_for("claims.my_claims"))
