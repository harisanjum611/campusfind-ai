"""Administrator console: analytics, users, reports, matches, claims, rewards, notifications, locations."""
from __future__ import annotations

import json
import math

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user

from ..ai import model_registry
from ..database.repositories import analytics
from ..database.repositories import claims as claims_repo
from ..database.repositories import items as items_repo
from ..database.repositories import matches as matches_repo
from ..database.repositories import misc as misc_repo
from ..database.repositories import rewards as rewards_repo
from ..database.repositories import users as users_repo
from ..services import (claim_service, item_service, matching_service, notification_service, reference_data,
                        reward_service, validators)
from ..services.auth_service import admin_required
from ..services.validators import clean, parse_float, parse_int

bp = Blueprint("admin", __name__, url_prefix="/admin")
PER_PAGE = 20


@bp.before_request
@admin_required
def _guard():
    """Every /admin route requires an authenticated administrator."""
    return None


def _pages(total: int) -> int:
    return max(1, math.ceil(total / PER_PAGE))


# ---------------------------------------------------------------------------
# Dashboard & analytics
# ---------------------------------------------------------------------------
@bp.route("/")
def dashboard():
    return render_template("admin/dashboard.html", kpis=analytics.kpis(),
                           activity=analytics.recent_activity(8),
                           pending_claims=claims_repo.list_admin("pending", limit=5)[0],
                           top_matches=matches_repo.list_all("suggested", limit=5)[0],
                           ai_status=model_registry.status())


@bp.route("/api/analytics")
def analytics_api():
    def pairs(rows):
        return {"labels": [r["label"] for r in rows], "values": [r["value"] for r in rows]}

    daily = analytics.daily_reports(30)
    buckets = {r["bucket"]: r["value"] for r in analytics.score_distribution()}
    return jsonify(
        kpis=analytics.kpis(),
        lost_categories=pairs(analytics.category_breakdown("lost")),
        found_categories=pairs(analytics.category_breakdown("found")),
        locations=pairs(analytics.location_breakdown()),
        statuses=pairs(analytics.status_breakdown()),
        claims=pairs(analytics.claim_breakdown()),
        daily={"labels": [r["day"] for r in daily], "lost": [r["lost"] for r in daily],
               "found": [r["found"] for r in daily]},
        score_distribution={"labels": [f"{b * 10}–{b * 10 + 10}%" for b in range(10)],
                            "values": [buckets.get(b, 0) for b in range(10)]},
    )


@bp.route("/analytics")
def analytics_page():
    return render_template("admin/analytics.html", kpis=analytics.kpis())


# ---------------------------------------------------------------------------
# Students
# ---------------------------------------------------------------------------
@bp.route("/users")
def users():
    page = parse_int(request.args.get("page"), 1, 1)
    role = request.args.get("role") if request.args.get("role") in ("student", "admin") else None
    status = request.args.get("status") if request.args.get("status") in ("active", "suspended") else None
    q = clean(request.args.get("q"), 100)
    rows, total = users_repo.list_users(role, q, status, PER_PAGE, (page - 1) * PER_PAGE)
    return render_template("admin/users.html", users=rows, total=total, page=page, pages=_pages(total),
                           filters={"role": role, "status": status, "q": q or ""})


@bp.route("/users/<int:user_id>")
def user_detail(user_id):
    user = users_repo.get_by_id(user_id)
    if user is None:
        abort(404)
    items, _ = items_repo.search(user_id=user_id, limit=50)
    return render_template("admin/user_detail.html", user=user, items=items,
                           claims=claims_repo.for_claimant(user_id), history=rewards_repo.history(user_id, 30),
                           badges=reward_service.badge_overview(user_id), reason_labels=reward_service.REASON_LABELS)


@bp.route("/users/<int:user_id>/toggle", methods=["POST"])
def user_toggle(user_id):
    user = users_repo.get_by_id(user_id)
    if user is None:
        abort(404)
    if user_id == current_user.id:
        flash("You can't suspend your own account.", "error")
    else:
        users_repo.set_active(user_id, not user["is_active"])
        flash(f"{user['full_name']} {'suspended' if user['is_active'] else 'reactivated'}.", "success")
    return redirect(request.referrer or url_for("admin.users"))


@bp.route("/users/<int:user_id>/delete", methods=["POST"])
def user_delete(user_id):
    user = users_repo.get_by_id(user_id)
    if user is None:
        abort(404)
    if user["role"] == "admin":
        flash("Administrator accounts can't be deleted here.", "error")
        return redirect(url_for("admin.users"))
    users_repo.delete(user_id)
    flash(f"Deleted {user['full_name']} and their reports.", "info")
    return redirect(url_for("admin.users"))


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------
@bp.route("/items")
def items():
    page = parse_int(request.args.get("page"), 1, 1)
    args = request.args
    item_type = args.get("type") if args.get("type") in ("lost", "found") else None
    status = args.get("status") if args.get("status") in reference_data.ITEM_STATUSES else None
    category = args.get("category") if reference_data.is_valid_category(args.get("category")) else None
    q = clean(args.get("q"), 100)
    rows, total = items_repo.search(item_type=item_type, status=status, category=category, q=q,
                                    limit=PER_PAGE, offset=(page - 1) * PER_PAGE)
    return render_template("admin/items.html", items=rows, total=total, page=page, pages=_pages(total),
                           filters={"type": item_type, "status": status, "category": category, "q": q or ""},
                           statuses=reference_data.ITEM_STATUSES)


@bp.route("/items/<int:item_id>/status", methods=["POST"])
def item_status(item_id):
    item = items_repo.get(item_id)
    if item is None:
        abort(404)
    status = request.form.get("status")
    if status not in reference_data.ITEM_STATUSES:
        abort(400)
    items_repo.set_status(item_id, status)
    if status in ("open", "matched"):
        matching_service.refresh_item_status(item_id)
    flash(f"Status of \u201c{item['title']}\u201d set to {status}.", "success")
    return redirect(request.referrer or url_for("admin.items"))


@bp.route("/items/<int:item_id>/delete", methods=["POST"])
def item_delete(item_id):
    item = items_repo.get(item_id)
    if item is None:
        abort(404)
    item_service.delete_report(item, current_user.id, by_admin=True, reason=clean(request.form.get("reason"), 200))
    flash("Report removed.", "info")
    return redirect(url_for("admin.items"))


@bp.route("/items/<int:item_id>/rematch", methods=["POST"])
def item_rematch(item_id):
    if items_repo.get(item_id) is None:
        abort(404)
    summary = matching_service.process_item(item_id)
    if summary.get("error"):
        flash(f"AI processing failed: {summary['error']}", "error")
    else:
        flash(f"Re-analysed. {summary['new_matches']} new match(es).", "success")
    return redirect(request.referrer or url_for("items.detail", item_id=item_id))


# ---------------------------------------------------------------------------
# AI matches
# ---------------------------------------------------------------------------
@bp.route("/matches")
def matches():
    page = parse_int(request.args.get("page"), 1, 1)
    status = request.args.get("status") if request.args.get("status") in ("suggested", "confirmed", "dismissed") else None
    min_score = parse_float(request.args.get("min"), 0, 100) or 0
    rows, total = matches_repo.list_all(status, min_score / 100, PER_PAGE, (page - 1) * PER_PAGE)
    parsed = [dict(r, components=json.loads(r["components_used"] or "{}")) for r in rows]
    return render_template("admin/matches.html", matches=parsed, total=total, page=page, pages=_pages(total),
                           filters={"status": status, "min": int(min_score)}, ai_status=model_registry.status(),
                           threshold=current_app.config["MATCH_THRESHOLD"])


@bp.route("/matches/<int:match_id>/<action>", methods=["POST"])
def match_action(match_id, action):
    match = matches_repo.get(match_id)
    if match is None:
        abort(404)
    status = {"confirm": "confirmed", "dismiss": "dismissed", "reset": "suggested"}.get(action)
    if status is None:
        abort(400)
    matches_repo.set_status(match_id, status, current_user.id)
    matching_service.refresh_item_status(match["lost_item_id"])
    matching_service.refresh_item_status(match["found_item_id"])
    if status == "confirmed":
        notification_service.notify(
            match["lost_user_id"], "match", "An admin confirmed a likely match",
            f"\u201c{match['found_title']}\u201d was reviewed as a strong match for your lost "
            f"\u201c{match['lost_title']}\u201d. Submit a claim to verify ownership.",
            url_for("matches.detail", match_id=match_id))
    flash(f"Match {status}.", "success")
    return redirect(request.referrer or url_for("admin.matches"))


@bp.route("/matches/rebuild", methods=["POST"])
def rebuild():
    stats = matching_service.rebuild_all(notify=False)
    flash(f"Re-indexed {stats['items']} reports (text {stats['text']}, image {stats['image']}); "
          f"{stats['matches']} new matches.", "success")
    return redirect(url_for("admin.matches"))


# ---------------------------------------------------------------------------
# Claims
# ---------------------------------------------------------------------------
@bp.route("/claims")
def claims():
    page = parse_int(request.args.get("page"), 1, 1)
    status = request.args.get("status")
    status = status if status in ("pending", "approved", "rejected", "returned", "cancelled") else None
    rows, total = claims_repo.list_admin(status, PER_PAGE, (page - 1) * PER_PAGE)
    return render_template("admin/claims.html", claims=rows, total=total, page=page, pages=_pages(total),
                           filters={"status": status})


@bp.route("/claims/<int:claim_id>")
def claim_detail(claim_id):
    claim = claims_repo.get_admin(claim_id)
    if claim is None:
        abort(404)
    return render_template("admin/claim_detail.html", claim=claim, item=items_repo.get(claim["found_item_id"]),
                           lost_item=items_repo.get(claim["lost_item_id"]) if claim["lost_item_id"] else None,
                           others=[c for c in claims_repo.active_for_item(claim["found_item_id"]) if c["id"] != claim_id])


@bp.route("/claims/<int:claim_id>/<action>", methods=["POST"])
def claim_action(claim_id, action):
    notes = clean(request.form.get("notes"), 500)
    handlers = {"approve": claim_service.approve, "reject": claim_service.reject,
                "returned": claim_service.mark_returned}
    handler = handlers.get(action)
    if handler is None:
        abort(400)
    try:
        handler(claim_id, current_user, notes)
        flash({"approve": "Claim approved — claimant notified.", "reject": "Claim rejected — claimant notified.",
               "returned": "Item marked as returned. Finder rewarded."}[action], "success")
    except claim_service.ClaimError as exc:
        flash(str(exc), "error")
    return redirect(url_for("admin.claim_detail", claim_id=claim_id))


# ---------------------------------------------------------------------------
# Rewards
# ---------------------------------------------------------------------------
@bp.route("/rewards", methods=["GET", "POST"])
def rewards():
    if request.method == "POST":
        user_id = parse_int(request.form.get("user_id"))
        user = users_repo.get_by_id(user_id) if user_id else None
        note = clean(request.form.get("note"), 200)
        kind = request.form.get("kind")
        if user is None or user["role"] != "student":
            flash("Choose a valid student.", "error")
        elif not note:
            flash("Please add a note explaining the award.", "error")
        elif kind == "helpful":
            item_id = parse_int(request.form.get("item_id"))
            if item_id and items_repo.get(item_id) is None:
                item_id = None
            ok = reward_service.award_helpful(user_id, current_user.id, note, item_id)
            flash("Helpful contribution rewarded (+10)." if ok else "This contribution was already rewarded.",
                  "success" if ok else "warning")
        else:
            pts = parse_int(request.form.get("points"), None, -500, 500)
            if not pts:
                flash("Points must be a non-zero number between -500 and 500.", "error")
            else:
                reward_service.admin_adjust(user_id, pts, note, current_user.id)
                flash(f"Adjusted {user['full_name']}'s points by {pts:+d}.", "success")
        return redirect(url_for("admin.rewards"))
    students, _ = users_repo.list_users("student", status="active", limit=500)
    return render_template("admin/rewards.html", ledger=rewards_repo.recent_all(60), students=students,
                           leaderboard=users_repo.leaderboard(10), reason_labels=reward_service.REASON_LABELS,
                           total=rewards_repo.total_awarded(), rules=current_app.config["REWARD_POINTS"])


# ---------------------------------------------------------------------------
# Notifications (broadcast)
# ---------------------------------------------------------------------------
@bp.route("/notifications", methods=["GET", "POST"])
def notifications():
    if request.method == "POST":
        title = clean(request.form.get("title"), 150)
        message = clean(request.form.get("message"), 1000)
        target = request.form.get("target", "students")
        if not title or not message:
            flash("Title and message are required.", "error")
        else:
            ids = None
            if target == "user":
                uid = parse_int(request.form.get("user_id"))
                ids = [uid] if uid and users_repo.get_by_id(uid) else []
            count = notification_service.broadcast(title, message, None, ids)
            flash(f"Notification sent to {count} user(s).", "success" if count else "warning")
        return redirect(url_for("admin.notifications"))
    students, _ = users_repo.list_users("student", status="active", limit=500)
    return render_template("admin/notifications.html", history=misc_repo.recent_admin_broadcasts(20),
                           students=students)


# ---------------------------------------------------------------------------
# Campus locations & map settings
# ---------------------------------------------------------------------------
@bp.route("/locations", methods=["GET", "POST"])
def locations():
    if request.method == "POST":
        action = request.form.get("action")
        if action == "campus":
            lat = parse_float(request.form.get("latitude"), -90, 90)
            lng = parse_float(request.form.get("longitude"), -180, 180)
            zoom = parse_int(request.form.get("zoom"), 17, 3, 20)
            name = clean(request.form.get("name"), 100) or "Main Campus"
            misc_repo.set_setting("campus", {"name": name, "latitude": lat, "longitude": lng, "zoom": zoom})
            flash("Campus map settings saved.", "success")
        else:
            loc_id = parse_int(request.form.get("location_id"))
            name = clean(request.form.get("name"), 100)
            kind = request.form.get("kind") if request.form.get("kind") in reference_data.LOCATION_KINDS else "other"
            lat = parse_float(request.form.get("latitude"), -90, 90)
            lng = parse_float(request.form.get("longitude"), -180, 180)
            if (lat is None) != (lng is None):
                lat = lng = None
            desc = clean(request.form.get("description"), 300)
            if action == "delete" and loc_id:
                misc_repo.delete_location(loc_id)
                flash("Location deleted.", "info")
            elif not name:
                flash("Location name is required.", "error")
            elif misc_repo.location_name_exists(name, loc_id):
                flash("A location with this name already exists.", "error")
            elif loc_id:
                misc_repo.update_location(loc_id, name, kind, lat, lng, desc, bool(request.form.get("is_active", "1") == "1"))
                flash(f"Location \u201c{name}\u201d updated.", "success")
            else:
                misc_repo.create_location(name, kind, lat, lng, desc)
                flash(f"Location \u201c{name}\u201d added.", "success")
        return redirect(url_for("admin.locations"))
    return render_template("admin/locations.html", locations=misc_repo.list_locations(active_only=False),
                           campus=misc_repo.get_setting("campus", {}) or {}, kinds=reference_data.LOCATION_KINDS)


@bp.route("/system")
def system():
    cfg = current_app.config
    return render_template("admin/system.html", ai_status=model_registry.status(), weights=cfg["MATCH_WEIGHTS"],
                           calibration=cfg["CALIBRATION"], threshold=cfg["MATCH_THRESHOLD"],
                           notify_threshold=cfg["MATCH_NOTIFY_THRESHOLD"], decay=cfg["LOCATION_DECAY_METERS"],
                           text_model=cfg["TEXT_MODEL_NAME"], llm=bool(cfg.get("LLM_PROVIDER") and cfg.get("LLM_API_KEY")),
                           conversations=misc_repo.count_conversations())


@bp.route("/api/ai-status")
def ai_status():
    return jsonify(model_registry.status())
