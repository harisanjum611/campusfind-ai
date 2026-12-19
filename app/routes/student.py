"""Student dashboard, profile and rewards."""
from __future__ import annotations

from flask import Blueprint, current_app, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..database.repositories import claims as claims_repo
from ..database.repositories import items as items_repo
from ..database.repositories import matches as matches_repo
from ..database.repositories import misc as misc_repo
from ..database.repositories import rewards as rewards_repo
from ..database.repositories import users as users_repo
from ..services import reward_service, upload_service, validators
from ..services.auth_service import hash_password, student_required, verify_password

bp = Blueprint("student", __name__)


@bp.route("/dashboard")
@login_required
def dashboard():
    if current_user.is_admin:
        return redirect(url_for("admin.dashboard"))
    uid = current_user.id
    my_items, _ = items_repo.search(user_id=uid, limit=6)
    stats = {
        "lost": items_repo.count("lost", user_id=uid),
        "found": items_repo.count("found", user_id=uid),
        "matches": matches_repo.count_for_owner(uid),
        "points": users_repo.get_by_id(uid)["total_points"],
    }
    top_matches = matches_repo.for_owner(uid)[:4]
    recent_found, _ = items_repo.search(item_type="found", statuses=["open", "matched"], limit=4)
    claims = claims_repo.for_claimant(uid)[:4]
    notifications = misc_repo.list_notifications(uid, limit=5)
    return render_template("student/dashboard.html", stats=stats, my_items=my_items, top_matches=top_matches,
                           recent_found=recent_found, claims=claims, notifications=notifications,
                           milestone=reward_service.next_milestone(stats["points"]))


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    errors = {}
    user = users_repo.get_by_id(current_user.id)
    if request.method == "POST":
        try:
            data = validators.validate_profile(request.form)
            users_repo.update_profile(current_user.id, **data)
            flash("Profile updated.", "success")
            return redirect(url_for("student.profile"))
        except validators.ValidationError as exc:
            errors = exc.errors
    stats = {
        "reports": items_repo.count(user_id=current_user.id),
        "returned": rewards_repo.count_by_reason(current_user.id, "item_returned"),
        "badges": len(rewards_repo.badges(current_user.id)),
    }
    return render_template("student/profile.html", user=user, errors=errors, stats=stats)


@bp.route("/profile/avatar", methods=["POST"])
@login_required
def avatar():
    user = users_repo.get_by_id(current_user.id)
    if request.form.get("remove"):
        upload_service.delete_image(user["avatar_path"])
        users_repo.update_avatar(current_user.id, None)
        flash("Profile photo removed.", "info")
        return redirect(url_for("student.profile"))
    try:
        path = upload_service.save_image(request.files.get("avatar"), "avatars", max_dim=400)
    except upload_service.UploadError as exc:
        flash(str(exc), "error")
        return redirect(url_for("student.profile"))
    if path:
        upload_service.delete_image(user["avatar_path"])
        users_repo.update_avatar(current_user.id, path)
        flash("Profile photo updated.", "success")
    return redirect(url_for("student.profile"))


@bp.route("/profile/password", methods=["POST"])
@login_required
def change_password():
    current = request.form.get("current_password") or ""
    new = request.form.get("new_password") or ""
    if not verify_password(current_user.id, current):
        flash("Current password is incorrect.", "error")
    elif (problem := validators.password_problems(new)):
        flash(problem, "error")
    elif new != request.form.get("confirm_password"):
        flash("New passwords do not match.", "error")
    else:
        users_repo.update_password(current_user.id, hash_password(new))
        flash("Password changed successfully.", "success")
    return redirect(url_for("student.profile"))


@bp.route("/rewards")
@student_required
def rewards():
    points = users_repo.get_by_id(current_user.id)["total_points"]
    return render_template(
        "student/rewards.html",
        points=points,
        history=rewards_repo.history(current_user.id),
        badges=reward_service.badge_overview(current_user.id),
        milestone=reward_service.next_milestone(points),
        leaderboard=users_repo.leaderboard(10),
        reason_labels=reward_service.REASON_LABELS,
        rules=current_app.config["REWARD_POINTS"],
    )
