"""Reward points and achievement badges.

Rules (configurable in ``config.REWARD_POINTS``):
* found_report          +10  — once per found item          key: found_report:item:<id>
* item_returned         +50  — once per returned found item key: item_returned:item:<id>
* helpful_contribution  +10  — admin-verified, once per item key: helpful:item:<id>:user:<uid>
                                (or per free-form contribution key)
Duplicates are blocked by the UNIQUE ``dedupe_key`` column.
"""
from __future__ import annotations

import uuid

from flask import current_app, url_for

from ..database.connection import get_db, transaction
from ..database.repositories import rewards as repo
from . import notification_service

BADGES = [
    {"code": "first_report", "name": "First Step", "icon": "footprints",
     "description": "Submitted your first lost or found report."},
    {"code": "first_finder", "name": "First Finder", "icon": "search-check",
     "description": "Reported your first found item."},
    {"code": "good_samaritan", "name": "Good Samaritan", "icon": "heart-handshake",
     "description": "An item you found was returned to its owner."},
    {"code": "campus_hero", "name": "Campus Hero", "icon": "shield-check",
     "description": "Helped return 5 items to their owners."},
    {"code": "trusted_helper", "name": "Trusted Helper", "icon": "badge-check",
     "description": "Received a verified helpful-contribution award."},
    {"code": "points_100", "name": "Rising Star", "icon": "star",
     "description": "Reached 100 reward points."},
    {"code": "points_250", "name": "Guardian", "icon": "award",
     "description": "Reached 250 reward points."},
    {"code": "points_500", "name": "Legend", "icon": "crown",
     "description": "Reached 500 reward points."},
]
BADGE_BY_CODE = {b["code"]: b for b in BADGES}

REASON_LABELS = {
    "found_report": "Found item reported",
    "item_returned": "Item returned to owner",
    "helpful_contribution": "Verified helpful contribution",
    "admin_adjustment": "Admin adjustment",
    "reversal": "Reward reversed",
}


def _points(reason: str) -> int:
    return int(current_app.config["REWARD_POINTS"][reason])


def award(user_id: int, reason: str, dedupe_key: str, item_id: int | None = None,
          claim_id: int | None = None, awarded_by: int | None = None, note: str | None = None,
          points: int | None = None, notify: bool = True) -> bool:
    """Award points atomically. Returns False if this reward was already granted."""
    pts = points if points is not None else _points(reason)
    with transaction() as conn:
        created = repo.insert_reward(user_id, pts, reason, dedupe_key, item_id, claim_id, awarded_by, note,
                                     conn=conn)
        new_badges = _evaluate_badges(user_id, conn) if created else []
    if created and notify:
        from flask import has_request_context

        rewards_url = url_for("student.rewards") if has_request_context() else "/rewards"
        sign = "+" if pts > 0 else ""
        notification_service.notify(
            user_id, "reward", f"{sign}{pts} reward points",
            f"{REASON_LABELS.get(reason, reason)}" + (f": {note}" if note else "."),
            rewards_url,
        )
        for badge in new_badges:
            notification_service.notify(
                user_id, "reward", f"New badge unlocked: {badge['name']}", badge["description"],
                rewards_url,
            )
    return created


def reverse(original_key: str, awarded_by: int | None = None, note: str | None = None) -> bool:
    """Reverse a previously granted reward (e.g. a spam found-report was removed)."""
    original = repo.get_by_key(original_key)
    if original is None:
        return False
    with transaction() as conn:
        return repo.insert_reward(
            original["user_id"], -original["points"], "reversal", f"reversal:{original_key}",
            original["item_id"], original["claim_id"], awarded_by, note or "Reward reversed", conn=conn,
        )


def admin_adjust(user_id: int, points: int, note: str, admin_id: int) -> bool:
    return award(user_id, "admin_adjustment", f"admin_adjustment:{uuid.uuid4().hex}",
                 awarded_by=admin_id, note=note, points=points)


def award_helpful(user_id: int, admin_id: int, note: str, item_id: int | None = None) -> bool:
    key = f"helpful:item:{item_id}:user:{user_id}" if item_id else f"helpful:{uuid.uuid4().hex}"
    return award(user_id, "helpful_contribution", key, item_id=item_id, awarded_by=admin_id, note=note)


def _evaluate_badges(user_id: int, conn) -> list[dict]:
    from ..database.connection import query_value

    reports = query_value("SELECT COUNT(*) FROM items WHERE user_id = ?", (user_id,), conn=conn, default=0)
    found_reports = repo.count_by_reason(user_id, "found_report", conn=conn)
    returns = repo.count_by_reason(user_id, "item_returned", conn=conn)
    helpful = repo.count_by_reason(user_id, "helpful_contribution", conn=conn)
    points = repo.total_points(user_id, conn=conn)

    earned = []
    checks = {
        "first_report": reports >= 1,
        "first_finder": found_reports >= 1,
        "good_samaritan": returns >= 1,
        "campus_hero": returns >= 5,
        "trusted_helper": helpful >= 1,
        "points_100": points >= 100,
        "points_250": points >= 250,
        "points_500": points >= 500,
    }
    for code, ok in checks.items():
        if ok and repo.add_badge(user_id, code, conn=conn):
            earned.append(BADGE_BY_CODE[code])
    return earned


def refresh_badges(user_id: int) -> list[dict]:
    with transaction(get_db()) as conn:
        return _evaluate_badges(user_id, conn)


def badge_overview(user_id: int) -> list[dict]:
    owned = {r["badge_code"]: r["awarded_at"] for r in repo.badges(user_id)}
    return [dict(b, earned=b["code"] in owned, awarded_at=owned.get(b["code"])) for b in BADGES]


def next_milestone(points: int) -> dict:
    for target in (100, 250, 500, 1000):
        if points < target:
            prev = {100: 0, 250: 100, 500: 250, 1000: 500}[target]
            return {"target": target, "remaining": target - points,
                    "progress": round((points - prev) / (target - prev) * 100)}
    return {"target": None, "remaining": 0, "progress": 100}
