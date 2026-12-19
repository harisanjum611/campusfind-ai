"""Match repository — AI-generated lost/found pairs."""
from __future__ import annotations

import json

from ..connection import execute, query_all, query_one, query_value, utcnow

MATCH_SELECT = """
SELECT m.*,
       li.title AS lost_title, li.user_id AS lost_user_id, li.image_path AS lost_image,
       li.category AS lost_category, li.status AS lost_status, li.event_date AS lost_date,
       li.description AS lost_description, li.color AS lost_color,
       fi.title AS found_title, fi.user_id AS found_user_id, fi.image_path AS found_image,
       fi.category AS found_category, fi.status AS found_status, fi.event_date AS found_date,
       fi.description AS found_description, fi.color AS found_color,
       ll.name AS lost_location, fl.name AS found_location,
       lu.full_name AS lost_user_name, fu.full_name AS found_user_name
FROM matches m
JOIN items li ON li.id = m.lost_item_id
JOIN items fi ON fi.id = m.found_item_id
LEFT JOIN locations ll ON ll.id = li.location_id
LEFT JOIN locations fl ON fl.id = fi.location_id
JOIN users lu ON lu.id = li.user_id
JOIN users fu ON fu.id = fi.user_id
"""


def upsert(lost_item_id: int, found_item_id: int, scores: dict, conn=None) -> tuple[int, bool]:
    """Insert or refresh a match. Returns (match_id, is_new). Dismissed matches stay dismissed."""
    existing = query_one(
        "SELECT id, status FROM matches WHERE lost_item_id = ? AND found_item_id = ?",
        (lost_item_id, found_item_id), conn=conn,
    )
    params = (
        scores["text"], scores.get("image"), scores.get("category"), scores.get("location"),
        scores["overall"], json.dumps(scores.get("raw", {})), json.dumps(scores.get("components", {})),
    )
    if existing:
        execute(
            """UPDATE matches SET text_score = ?, image_score = ?, category_score = ?, location_score = ?,
                      overall_score = ?, raw_scores = ?, components_used = ?, updated_at = ?
               WHERE id = ?""",
            params + (utcnow(), existing["id"]), conn=conn, commit=conn is None,
        )
        return existing["id"], False
    match_id = execute(
        """INSERT INTO matches (text_score, image_score, category_score, location_score, overall_score,
                                raw_scores, components_used, lost_item_id, found_item_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
        params + (lost_item_id, found_item_id), conn=conn, commit=conn is None,
    )
    return match_id, True


def delete_below(item_id: int, keep_ids: list[int], conn=None) -> None:
    """Remove stale suggested matches for an item that are no longer above threshold."""
    placeholders = ", ".join("?" for _ in keep_ids) or "NULL"
    execute(
        f"""DELETE FROM matches WHERE status = 'suggested'
            AND (lost_item_id = ? OR found_item_id = ?) AND id NOT IN ({placeholders})""",
        [item_id, item_id] + keep_ids, conn=conn,
    )


def get(match_id: int):
    return query_one(MATCH_SELECT + " WHERE m.id = ?", (match_id,))


def for_item(item_id: int, include_dismissed: bool = False):
    status_clause = "" if include_dismissed else "AND m.status != 'dismissed'"
    return query_all(
        MATCH_SELECT + f" WHERE (m.lost_item_id = ? OR m.found_item_id = ?) {status_clause}"
                       " ORDER BY m.overall_score DESC",
        (item_id, item_id),
    )


def for_owner(user_id: int):
    """Matches where the user is the owner of the lost item."""
    return query_all(
        MATCH_SELECT + " WHERE li.user_id = ? AND m.status != 'dismissed' "
                       "AND fi.status IN ('open','matched','claimed') ORDER BY m.overall_score DESC",
        (user_id,),
    )


def for_finder(user_id: int):
    return query_all(
        MATCH_SELECT + " WHERE fi.user_id = ? AND m.status != 'dismissed' ORDER BY m.overall_score DESC",
        (user_id,),
    )


def list_all(status: str | None = None, min_score: float = 0.0, limit: int = 50, offset: int = 0):
    where, params = ["m.overall_score >= ?"], [min_score]
    if status:
        where.append("m.status = ?")
        params.append(status)
    clause = " AND ".join(where)
    total = query_value(f"SELECT COUNT(*) FROM matches m WHERE {clause}", params, default=0)
    rows = query_all(
        MATCH_SELECT + f" WHERE {clause} ORDER BY m.overall_score DESC, m.id DESC LIMIT ? OFFSET ?",
        params + [limit, offset],
    )
    return rows, total


def set_status(match_id: int, status: str, reviewed_by: int | None = None) -> None:
    execute(
        "UPDATE matches SET status = ?, reviewed_by = ?, updated_at = ? WHERE id = ?",
        (status, reviewed_by, utcnow(), match_id),
    )


def count(status: str | None = None) -> int:
    if status:
        return query_value("SELECT COUNT(*) FROM matches WHERE status = ?", (status,), default=0)
    return query_value("SELECT COUNT(*) FROM matches", default=0)


def count_for_owner(user_id: int) -> int:
    return query_value(
        """SELECT COUNT(*) FROM matches m JOIN items li ON li.id = m.lost_item_id
           JOIN items fi ON fi.id = m.found_item_id
           WHERE li.user_id = ? AND m.status != 'dismissed' AND fi.status IN ('open','matched','claimed')""",
        (user_id,), default=0,
    )
