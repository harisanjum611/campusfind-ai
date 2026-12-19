"""Lost/found report business logic."""
from __future__ import annotations

from flask import url_for

from ..database.repositories import claims as claims_repo
from ..database.repositories import items as items_repo
from ..database.repositories import misc as misc_repo
from . import matching_service, notification_service, reward_service, upload_service, validators


def valid_location_ids() -> set[int]:
    return {r["id"] for r in misc_repo.list_locations(active_only=True)}


def create_report(user, item_type: str, form, file) -> tuple[int, dict]:
    if item_type not in ("lost", "found"):
        raise validators.ValidationError({"type": "Invalid report type."})
    data = validators.validate_item(form, item_type, valid_location_ids())
    try:
        image_path = upload_service.save_image(file, "items")
    except upload_service.UploadError as exc:
        raise validators.ValidationError({"image": str(exc)}) from exc

    item_id = items_repo.create(user_id=user.id, type=item_type, image_path=image_path, **data)

    if item_type == "found":
        reward_service.award(user.id, "found_report", f"found_report:item:{item_id}", item_id=item_id,
                             note=data["title"])
    else:
        reward_service.refresh_badges(user.id)

    summary = matching_service.process_item(item_id)
    return item_id, summary


def update_report(item, form, file, remove_image: bool = False) -> dict:
    data = validators.validate_item(form, item["type"], valid_location_ids())
    old_image = item["image_path"]
    new_image = old_image
    try:
        uploaded = upload_service.save_image(file, "items")
    except upload_service.UploadError as exc:
        raise validators.ValidationError({"image": str(exc)}) from exc
    if uploaded:
        new_image = uploaded
    elif remove_image:
        new_image = None
    if item["type"] == "lost":
        data.pop("private_details", None)
    items_repo.update(item["id"], image_path=new_image, **data)
    if new_image != old_image:
        upload_service.delete_image(old_image)
    return matching_service.process_item(item["id"])


def delete_report(item, actor_id: int, by_admin: bool = False, reason: str | None = None) -> None:
    if claims_repo.active_for_item(item["id"]) and not by_admin:
        raise validators.ValidationError({"item": "This item has an active claim and can't be deleted."})
    if item["type"] == "found" and item["status"] != "returned":
        # Prevent point farming via create/delete cycles.
        reward_service.reverse(f"found_report:item:{item['id']}", awarded_by=actor_id if by_admin else None,
                               note=f"Report removed: {item['title']}")
    upload_service.delete_image(item["image_path"])
    items_repo.delete(item["id"])
    if by_admin and item["user_id"] != actor_id:
        notification_service.notify(
            item["user_id"], "admin", "Your report was removed",
            f"\u201c{item['title']}\u201d was removed by an administrator." + (f" Reason: {reason}" if reason else ""),
            url_for("items.my_reports"),
        )


def close_report(item) -> None:
    items_repo.set_status(item["id"], "closed")


def reopen_report(item) -> None:
    items_repo.set_status(item["id"], "open")
    matching_service.process_item(item["id"], notify=False)


def can_view_private(item, user) -> bool:
    return bool(user and user.is_authenticated and (user.is_admin or user.id == item["user_id"]))
