"""Rewards ledger & badges repository."""
from __future__ import annotations

from ..connection import execute, query_all, query_one, query_value


def insert_reward(user_id: int, points: int, reason: str, dedupe_key: str, item_id=None, claim_id=None,
                  awarded_by=None, note=None, conn=None) -> bool:
    """Insert a ledger row; returns False if dedupe_key already exists (duplicate prevented)."""
    db = conn
    cur = db.execute(
        """INSERT INTO rewards (user_id, points, reason, dedupe_key, item_id, claim_id, awarded_by, note)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT(dedupe_key) DO NOTHING""",
        (user_id, points, reason, dedupe_key, item_id, claim_id, awarded_by, note),
    )
    if cur.rowcount == 0:
        return False
    db.execute("UPDATE users SET total_points = MAX(0, total_points + ?) WHERE id = ?", (points, user_id))
    return True


def get_by_key(dedupe_key: str, conn=None):
    return query_one("SELECT * FROM rewards WHERE dedupe_key = ?", (dedupe_key,), conn=conn)


def history(user_id: int, limit: int = 100):
    return query_all(
        """SELECT r.*, i.title AS item_title, a.full_name AS awarded_by_name
           FROM rewards r LEFT JOIN items i ON i.id = r.item_id LEFT JOIN users a ON a.id = r.awarded_by
           WHERE r.user_id = ? ORDER BY r.id DESC LIMIT ?""",
        (user_id, limit),
    )


def recent_all(limit: int = 50, offset: int = 0):
    return query_all(
        """SELECT r.*, u.full_name AS user_name, i.title AS item_title, a.full_name AS awarded_by_name
           FROM rewards r JOIN users u ON u.id = r.user_id LEFT JOIN items i ON i.id = r.item_id
           LEFT JOIN users a ON a.id = r.awarded_by ORDER BY r.id DESC LIMIT ? OFFSET ?""",
        (limit, offset),
    )


def count_by_reason(user_id: int, reason: str, conn=None) -> int:
    return query_value(
        """SELECT COUNT(*) FROM rewards r WHERE r.user_id = ? AND r.reason = ?
           AND NOT EXISTS (SELECT 1 FROM rewards x WHERE x.dedupe_key = 'reversal:' || r.dedupe_key)""",
        (user_id, reason), conn=conn, default=0,
    )


def total_points(user_id: int, conn=None) -> int:
    return query_value("SELECT total_points FROM users WHERE id = ?", (user_id,), conn=conn, default=0)


def total_awarded() -> int:
    return query_value("SELECT COALESCE(SUM(points), 0) FROM rewards", default=0)


def add_badge(user_id: int, code: str, conn=None) -> bool:
    cur = conn.execute(
        "INSERT INTO user_badges (user_id, badge_code) VALUES (?, ?) ON CONFLICT DO NOTHING", (user_id, code)
    )
    return cur.rowcount > 0


def badges(user_id: int):
    return query_all("SELECT badge_code, awarded_at FROM user_badges WHERE user_id = ?", (user_id,))
