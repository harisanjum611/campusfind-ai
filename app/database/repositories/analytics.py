"""Aggregate queries for the admin analytics dashboard."""
from __future__ import annotations

from ..connection import query_all, query_value


def kpis() -> dict:
    v = lambda sql, p=(): query_value(sql, p, default=0)  # noqa: E731
    students = v("SELECT COUNT(*) FROM users WHERE role = 'student'")
    lost = v("SELECT COUNT(*) FROM items WHERE type = 'lost'")
    found = v("SELECT COUNT(*) FROM items WHERE type = 'found'")
    recovered = v("SELECT COUNT(*) FROM claims WHERE status = 'returned'")
    pending = v("SELECT COUNT(*) FROM claims WHERE status = 'pending'")
    matches = v("SELECT COUNT(*) FROM matches WHERE status != 'dismissed'")
    confirmed = v("SELECT COUNT(*) FROM matches WHERE status = 'confirmed'")
    avg_score = query_value("SELECT AVG(overall_score) FROM matches WHERE status != 'dismissed'", default=0.0)
    points = v("SELECT COALESCE(SUM(points), 0) FROM rewards")
    open_items = v("SELECT COUNT(*) FROM items WHERE status IN ('open','matched')")
    return {
        "students": students, "lost": lost, "found": found, "recovered": recovered,
        "pending_claims": pending, "matches": matches, "confirmed_matches": confirmed,
        "avg_match_score": round((avg_score or 0) * 100, 1),
        # Recovery rate = returned items / lost reports (share of losses resolved through the platform)
        "recovery_rate": round(recovered / lost * 100, 1) if lost else 0.0,
        "points_awarded": points, "open_items": open_items,
    }


def category_breakdown(item_type: str = "lost", limit: int = 8):
    return query_all(
        "SELECT category AS label, COUNT(*) AS value FROM items WHERE type = ? GROUP BY category "
        "ORDER BY value DESC LIMIT ?", (item_type, limit))


def location_breakdown(limit: int = 8):
    return query_all(
        """SELECT COALESCE(l.name, 'Pinned on map') AS label, COUNT(*) AS value
           FROM items i LEFT JOIN locations l ON l.id = i.location_id
           GROUP BY COALESCE(l.name, 'Pinned on map') ORDER BY value DESC LIMIT ?""", (limit,))


def status_breakdown():
    return query_all("SELECT status AS label, COUNT(*) AS value FROM items GROUP BY status ORDER BY value DESC")


def daily_reports(days: int = 30):
    return query_all(
        """SELECT substr(created_at, 1, 10) AS day,
                  SUM(CASE WHEN type = 'lost' THEN 1 ELSE 0 END)  AS lost,
                  SUM(CASE WHEN type = 'found' THEN 1 ELSE 0 END) AS found
           FROM items WHERE created_at >= date('now', ?)
           GROUP BY day ORDER BY day""", (f"-{int(days)} days",))


def score_distribution():
    return query_all(
        """SELECT CAST(MIN(overall_score * 10, 9) AS INTEGER) AS bucket, COUNT(*) AS value
           FROM matches WHERE status != 'dismissed' GROUP BY bucket ORDER BY bucket""")


def claim_breakdown():
    return query_all("SELECT status AS label, COUNT(*) AS value FROM claims GROUP BY status")


def recent_activity(limit: int = 10):
    return query_all(
        """SELECT 'item' AS kind, i.id AS ref_id, i.type AS sub, i.title AS title, u.full_name AS actor,
                  i.created_at AS at
           FROM items i JOIN users u ON u.id = i.user_id
           UNION ALL
           SELECT 'claim', c.id, c.status, fi.title, u.full_name, c.created_at
           FROM claims c JOIN users u ON u.id = c.claimant_id JOIN items fi ON fi.id = c.found_item_id
           ORDER BY at DESC LIMIT ?""", (limit,))
