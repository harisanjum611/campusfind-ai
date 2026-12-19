"""Notifications, locations, settings and conversation repositories."""
from __future__ import annotations

import json

from ..connection import execute, query_all, query_one, query_value, utcnow


# ---------------------------------------------------------------------------
# Notifications
# ---------------------------------------------------------------------------
def create_notification(user_id: int, ntype: str, title: str, message: str, link: str | None = None,
                        conn=None, commit: bool = True) -> int:
    return execute(
        "INSERT INTO notifications (user_id, type, title, message, link) VALUES (?, ?, ?, ?, ?)",
        (user_id, ntype, title[:150], message[:1000], link), conn=conn, commit=commit,
    )


def list_notifications(user_id: int, limit: int = 20, unread_only: bool = False, offset: int = 0):
    clause = "AND is_read = 0" if unread_only else ""
    return query_all(
        f"""SELECT id, type, title, message, link, is_read, created_at FROM notifications
            WHERE user_id = ? {clause} ORDER BY id DESC LIMIT ? OFFSET ?""",
        (user_id, limit, offset),
    )


def count_notifications(user_id: int) -> int:
    return query_value("SELECT COUNT(*) FROM notifications WHERE user_id = ?", (user_id,), default=0)


def unread_count(user_id: int) -> int:
    return query_value("SELECT COUNT(*) FROM notifications WHERE user_id = ? AND is_read = 0",
                       (user_id,), default=0)


def latest_id(user_id: int) -> int:
    return query_value("SELECT MAX(id) FROM notifications WHERE user_id = ?", (user_id,), default=0)


def notifications_since(user_id: int, after_id: int):
    return query_all(
        """SELECT id, type, title, message, link, is_read, created_at FROM notifications
           WHERE user_id = ? AND id > ? ORDER BY id ASC LIMIT 20""",
        (user_id, after_id),
    )


def mark_read(user_id: int, notification_id: int) -> None:
    execute("UPDATE notifications SET is_read = 1 WHERE id = ? AND user_id = ?", (notification_id, user_id))


def mark_all_read(user_id: int) -> None:
    execute("UPDATE notifications SET is_read = 1 WHERE user_id = ? AND is_read = 0", (user_id,))


def delete_notification(user_id: int, notification_id: int) -> None:
    execute("DELETE FROM notifications WHERE id = ? AND user_id = ?", (notification_id, user_id))


def recent_admin_broadcasts(limit: int = 20):
    return query_all(
        """SELECT title, message, link, MIN(created_at) AS created_at, COUNT(*) AS recipients,
                  SUM(is_read) AS read_count
           FROM notifications WHERE type = 'admin'
           GROUP BY title, message, link, substr(created_at, 1, 16)
           ORDER BY created_at DESC LIMIT ?""",
        (limit,),
    )


# ---------------------------------------------------------------------------
# Locations
# ---------------------------------------------------------------------------
def list_locations(active_only: bool = True):
    clause = "WHERE is_active = 1" if active_only else ""
    return query_all(
        f"""SELECT l.*, (SELECT COUNT(*) FROM items i WHERE i.location_id = l.id) AS item_count
            FROM locations l {clause} ORDER BY name COLLATE NOCASE""")


def get_location(location_id: int):
    return query_one("SELECT * FROM locations WHERE id = ?", (location_id,))


def location_name_exists(name: str, exclude_id: int | None = None) -> bool:
    return bool(query_value("SELECT 1 FROM locations WHERE name = ? COLLATE NOCASE AND id != ?",
                            (name, exclude_id or -1)))


def create_location(name: str, kind: str, latitude, longitude, description: str | None, conn=None) -> int:
    return execute(
        "INSERT INTO locations (name, kind, latitude, longitude, description) VALUES (?, ?, ?, ?, ?)",
        (name, kind, latitude, longitude, description), conn=conn,
    )


def update_location(location_id: int, name: str, kind: str, latitude, longitude, description,
                    is_active: bool) -> None:
    execute(
        """UPDATE locations SET name = ?, kind = ?, latitude = ?, longitude = ?, description = ?,
                  is_active = ? WHERE id = ?""",
        (name, kind, latitude, longitude, description, 1 if is_active else 0, location_id),
    )


def delete_location(location_id: int) -> None:
    execute("DELETE FROM locations WHERE id = ?", (location_id,))


# ---------------------------------------------------------------------------
# Settings (key/value JSON)
# ---------------------------------------------------------------------------
def get_setting(key: str, default=None):
    raw = query_value("SELECT value FROM settings WHERE key = ?", (key,))
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except ValueError:
        return default


def set_setting(key: str, value, conn=None) -> None:
    execute(
        "INSERT INTO settings (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)), conn=conn,
    )


# ---------------------------------------------------------------------------
# Conversations
# ---------------------------------------------------------------------------
def create_conversation(user_id: int, title: str = "New conversation") -> int:
    return execute("INSERT INTO conversations (user_id, title) VALUES (?, ?)", (user_id, title[:80]))


def get_conversation(conversation_id: int, user_id: int):
    return query_one("SELECT * FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id))


def list_conversations(user_id: int, limit: int = 30):
    return query_all(
        """SELECT c.*, (SELECT COUNT(*) FROM conversation_messages m WHERE m.conversation_id = c.id) AS message_count
           FROM conversations c WHERE user_id = ? ORDER BY updated_at DESC, id DESC LIMIT ?""",
        (user_id, limit),
    )


def rename_conversation(conversation_id: int, title: str) -> None:
    execute("UPDATE conversations SET title = ? WHERE id = ?", (title[:80], conversation_id))


def delete_conversation(conversation_id: int, user_id: int) -> None:
    execute("DELETE FROM conversations WHERE id = ? AND user_id = ?", (conversation_id, user_id))


def add_message(conversation_id: int, role: str, content: str, intent: str | None = None,
                item_refs: list[int] | None = None) -> int:
    mid = execute(
        "INSERT INTO conversation_messages (conversation_id, role, content, intent, item_refs) VALUES (?, ?, ?, ?, ?)",
        (conversation_id, role, content[:4000], intent, json.dumps(item_refs or [])),
    )
    execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (utcnow(), conversation_id))
    return mid


def list_messages(conversation_id: int, limit: int = 200):
    return query_all(
        "SELECT * FROM conversation_messages WHERE conversation_id = ? ORDER BY id ASC LIMIT ?",
        (conversation_id, limit),
    )


def count_conversations() -> int:
    return query_value("SELECT COUNT(*) FROM conversations", default=0)
