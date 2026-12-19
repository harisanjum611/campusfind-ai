"""Campus map page + JSON APIs, notification polling, and authenticated media serving."""
from __future__ import annotations

from flask import Blueprint, abort, jsonify, render_template, request, send_file, url_for
from flask_login import current_user, login_required

from ..database.repositories import items as items_repo
from ..database.repositories import misc as misc_repo
from ..database.repositories import users as users_repo
from ..services import notification_service, reference_data, upload_service
from ..services.validators import parse_int

map_bp = Blueprint("map", __name__)
notifications_bp = Blueprint("notifications", __name__)
uploads_bp = Blueprint("uploads", __name__, url_prefix="/media")


# ---------------------------------------------------------------------------
# Map
# ---------------------------------------------------------------------------
@map_bp.route("/map")
@login_required
def index():
    return render_template("map/index.html", campus=misc_repo.get_setting("campus", {}) or {})


@map_bp.route("/api/map/items")
@login_required
def map_items():
    category = request.args.get("category")
    category = category if reference_data.is_valid_category(category) else None
    item_type = request.args.get("type")
    features = []
    for r in items_repo.map_items(category, item_type):
        lat = r["latitude"] if r["latitude"] is not None else r["location_lat"]
        lng = r["longitude"] if r["longitude"] is not None else r["location_lng"]
        features.append({
            "id": r["id"], "type": r["type"], "title": r["title"], "category": r["category"],
            "color": r["color"], "status": r["status"], "event_date": r["event_date"],
            "location": r["location_name"], "location_detail": r["location_detail"],
            "lat": lat, "lng": lng, "exact": r["latitude"] is not None,
            "icon": reference_data.category_icon(r["category"]),
            "image": url_for("uploads.item_image", item_id=r["id"]) if r["image_path"] else None,
            "url": url_for("items.detail", item_id=r["id"]),
        })
    return jsonify(items=features)


@map_bp.route("/api/map/locations")
@login_required
def map_locations():
    locs = [{"id": r["id"], "name": r["name"], "kind": r["kind"], "lat": r["latitude"], "lng": r["longitude"],
             "description": r["description"], "items": r["item_count"]}
            for r in misc_repo.list_locations()]
    return jsonify(locations=locs, campus=misc_repo.get_setting("campus", {}) or {})


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
@notifications_bp.route("/notifications")
@login_required
def page():
    page_no = parse_int(request.args.get("page"), 1, 1, 1000)
    rows = misc_repo.list_notifications(current_user.id, limit=30, offset=(page_no - 1) * 30)
    total = misc_repo.count_notifications(current_user.id)
    return render_template("notifications/index.html", notifications=rows, page=page_no,
                           pages=max(1, -(-total // 30)))


@notifications_bp.route("/api/notifications")
@login_required
def api_list():
    after = parse_int(request.args.get("after"), 0, 0)
    uid = current_user.id
    new = [notification_service.serialize(r) for r in misc_repo.notifications_since(uid, after)] if after else []
    recent = [notification_service.serialize(r) for r in misc_repo.list_notifications(uid, limit=12)]
    return jsonify(unread=misc_repo.unread_count(uid), latest_id=misc_repo.latest_id(uid), new=new, recent=recent)


@notifications_bp.route("/api/notifications/<int:nid>/read", methods=["POST"])
@login_required
def api_mark_read(nid):
    misc_repo.mark_read(current_user.id, nid)
    return jsonify(ok=True, unread=misc_repo.unread_count(current_user.id))


@notifications_bp.route("/api/notifications/read-all", methods=["POST"])
@login_required
def api_mark_all():
    misc_repo.mark_all_read(current_user.id)
    return jsonify(ok=True, unread=0)


@notifications_bp.route("/api/notifications/<int:nid>/delete", methods=["POST"])
@login_required
def api_delete(nid):
    misc_repo.delete_notification(current_user.id, nid)
    return jsonify(ok=True, unread=misc_repo.unread_count(current_user.id))


# ---------------------------------------------------------------------------
# Media (uploads live outside /static and require login)
# ---------------------------------------------------------------------------
def _send(relative: str | None):
    path = upload_service.absolute_path(relative)
    if path is None:
        abort(404)
    resp = send_file(path, mimetype="image/jpeg", max_age=3600, conditional=True)
    resp.headers["Cache-Control"] = "private, max-age=3600"
    return resp


@uploads_bp.route("/items/<int:item_id>")
@login_required
def item_image(item_id):
    item = items_repo.get(item_id)
    if item is None:
        abort(404)
    return _send(item["image_path"])


@uploads_bp.route("/avatars/<int:user_id>")
@login_required
def avatar(user_id):
    user = users_repo.get_by_id(user_id)
    if user is None:
        abort(404)
    return _send(user["avatar_path"])

bp = map_bp
