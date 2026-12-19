"""Lost & found reports: browse, report, detail, edit, delete."""
from __future__ import annotations

import math
from datetime import date

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..ai.model_registry import ModelUnavailable
from ..database.repositories import claims as claims_repo
from ..database.repositories import items as items_repo
from ..database.repositories import matches as matches_repo
from ..database.repositories import misc as misc_repo
from ..services import item_service, matching_service, reference_data, validators
from ..services.auth_service import student_required
from ..services.validators import parse_int

bp = Blueprint("items", __name__, url_prefix="/items")
PER_PAGE = 12


def _get_item_or_404(item_id: int):
    item = items_repo.get(item_id)
    if item is None:
        abort(404)
    return item


def _require_owner(item):
    if not (current_user.is_admin or item["user_id"] == current_user.id):
        abort(403)


def _campus_settings():
    return misc_repo.get_setting("campus", {}) or {}


@bp.route("/")
@login_required
def browse():
    args = request.args
    item_type = args.get("type") if args.get("type") in ("lost", "found") else None
    category = args.get("category") if reference_data.is_valid_category(args.get("category")) else None
    location_id = parse_int(args.get("location"))
    status = args.get("status") if args.get("status") in reference_data.ITEM_STATUSES else None
    q = validators.clean(args.get("q"), 100)
    sort = args.get("sort", "newest")
    mode = "ai" if args.get("mode") == "ai" and q else "keyword"
    page = parse_int(args.get("page"), 1, 1, 10_000)
    ai_scores, ai_error = {}, None

    if mode == "ai":
        try:
            ranked = matching_service.ai_search(q, item_type=item_type, category=category, location_id=location_id,
                                                limit=48, min_score=0.2)
            ai_scores = {i: s for i, s in ranked}
            rows = items_repo.get_many([i for i, _ in ranked])
            if status:
                rows = [r for r in rows if r["status"] == status]
            total = len(rows)
            rows = rows[(page - 1) * PER_PAGE: page * PER_PAGE]
        except ModelUnavailable as exc:
            ai_error, mode = str(exc), "keyword"
    if mode == "keyword":
        rows, total = items_repo.search(
            item_type=item_type, category=category, location_id=location_id, q=q, sort=sort,
            status=status, statuses=None if status else ["open", "matched", "claimed", "returned"],
            limit=PER_PAGE, offset=(page - 1) * PER_PAGE,
        )
    return render_template(
        "items/browse.html", items=rows, total=total, page=page, pages=max(1, math.ceil(total / PER_PAGE)),
        filters={"type": item_type, "category": category, "location": location_id, "status": status, "q": q or "",
                 "sort": sort, "mode": mode},
        locations=misc_repo.list_locations(), ai_scores=ai_scores, ai_error=ai_error,
    )


@bp.route("/mine")
@login_required
def my_reports():
    item_type = request.args.get("type") if request.args.get("type") in ("lost", "found") else None
    rows, total = items_repo.search(user_id=current_user.id, item_type=item_type, limit=100)
    return render_template("items/my_reports.html", items=rows, total=total, active_type=item_type)


@bp.route("/report/<item_type>", methods=["GET", "POST"])
@student_required
def report(item_type):
    if item_type not in ("lost", "found"):
        abort(404)
    errors, form = {}, {}
    if request.method == "POST":
        form = request.form
        try:
            item_id, summary = item_service.create_report(current_user, item_type, request.form,
                                                          request.files.get("image"))
            if summary.get("error"):
                flash("Report saved. AI analysis is temporarily unavailable — matches will be computed "
                      "when an admin re-runs the engine.", "warning")
            elif summary["new_matches"]:
                flash(f"Report submitted! The AI engine found {summary['new_matches']} potential "
                      f"match{'es' if summary['new_matches'] != 1 else ''}.", "success")
            else:
                flash("Report submitted. No strong matches yet — we'll notify you as soon as one appears.",
                      "success")
            if item_type == "found":
                flash(f"+{reward_points('found_report')} reward points for reporting a found item. Thank you!",
                      "reward")
            return redirect(url_for("items.detail", item_id=item_id))
        except validators.ValidationError as exc:
            errors = exc.errors
            flash("Please fix the highlighted fields.", "error")
    return render_template("items/report.html", item_type=item_type, errors=errors, form=form, item=None,
                           locations=misc_repo.list_locations(), campus=_campus_settings(),
                           colors=reference_data.colors(), today=date.today().isoformat())


def reward_points(reason: str) -> int:
    from flask import current_app

    return current_app.config["REWARD_POINTS"][reason]


@bp.route("/<int:item_id>")
@login_required
def detail(item_id):
    item = _get_item_or_404(item_id)
    is_owner = item["user_id"] == current_user.id
    can_private = item_service.can_view_private(item, current_user)
    matches = matches_repo.for_item(item_id) if (is_owner or current_user.is_admin) else []
    my_pending = claims_repo.pending_for_item_and_user(item_id, current_user.id)
    match_id_for_claim = None
    if item["type"] == "found" and not is_owner:
        for m in matches_repo.for_owner(current_user.id):
            if m["found_item_id"] == item_id:
                match_id_for_claim = m["id"]
                break
    return render_template(
        "items/detail.html", item=item, is_owner=is_owner, matches=matches,
        private_details=items_repo.get_private_details(item_id) if can_private else None,
        my_pending_claim=my_pending, match_id_for_claim=match_id_for_claim,
        claimable=item["type"] == "found" and item["status"] in ("open", "matched") and not is_owner
        and not current_user.is_admin,
    )


@bp.route("/<int:item_id>/edit", methods=["GET", "POST"])
@login_required
def edit(item_id):
    item = _get_item_or_404(item_id)
    _require_owner(item)
    if item["status"] in ("claimed", "returned"):
        flash("Claimed or returned reports can no longer be edited.", "warning")
        return redirect(url_for("items.detail", item_id=item_id))
    errors = {}
    form = dict(item)
    form["private_details"] = items_repo.get_private_details(item_id)
    if request.method == "POST":
        form = request.form
        try:
            item_service.update_report(item, request.form, request.files.get("image"),
                                       remove_image=bool(request.form.get("remove_image")))
            flash("Report updated and re-analysed by the AI engine.", "success")
            return redirect(url_for("items.detail", item_id=item_id))
        except validators.ValidationError as exc:
            errors = exc.errors
            flash("Please fix the highlighted fields.", "error")
    return render_template("items/report.html", item_type=item["type"], errors=errors, form=form, item=item,
                           locations=misc_repo.list_locations(), campus=_campus_settings(),
                           colors=reference_data.colors(), today=date.today().isoformat())


@bp.route("/<int:item_id>/delete", methods=["POST"])
@login_required
def delete(item_id):
    item = _get_item_or_404(item_id)
    _require_owner(item)
    try:
        item_service.delete_report(item, current_user.id, by_admin=current_user.is_admin and
                                   item["user_id"] != current_user.id, reason=request.form.get("reason"))
        flash("Report deleted.", "info")
    except validators.ValidationError as exc:
        flash(next(iter(exc.errors.values())), "error")
        return redirect(url_for("items.detail", item_id=item_id))
    return redirect(url_for("admin.items") if current_user.is_admin else url_for("items.my_reports"))


@bp.route("/<int:item_id>/close", methods=["POST"])
@login_required
def close(item_id):
    item = _get_item_or_404(item_id)
    _require_owner(item)
    if item["status"] in ("open", "matched"):
        item_service.close_report(item)
        flash("Report closed. It will no longer appear in matching.", "info")
    elif item["status"] == "closed":
        item_service.reopen_report(item)
        flash("Report reopened and re-analysed.", "success")
    return redirect(url_for("items.detail", item_id=item_id))
