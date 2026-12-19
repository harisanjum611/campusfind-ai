"""In-app notification service."""
from __future__ import annotations

from ..database.repositories import misc as repo
from ..database.repositories import users as users_repo


def notify(user_id: int, ntype: str, title: str, message: str, link: str | None = None,
           conn=None, commit: bool = True) -> int:
    return repo.create_notification(user_id, ntype, title, message, link, conn=conn, commit=commit)


def notify_admins(ntype: str, title: str, message: str, link: str | None = None) -> None:
    for admin_id in users_repo.list_admin_ids():
        repo.create_notification(admin_id, ntype, title, message, link)


def broadcast(title: str, message: str, link: str | None = None, user_ids: list[int] | None = None) -> int:
    """Admin announcement to a list of users (default: all active students)."""
    targets = user_ids if user_ids is not None else users_repo.list_active_student_ids()
    from ..database.connection import transaction

    with transaction() as conn:
        for uid in targets:
            repo.create_notification(uid, "admin", title, message, link, conn=conn, commit=False)
    return len(targets)


def serialize(row) -> dict:
    return {
        "id": row["id"], "type": row["type"], "title": row["title"], "message": row["message"],
        "link": row["link"], "is_read": bool(row["is_read"]), "created_at": row["created_at"],
    }
