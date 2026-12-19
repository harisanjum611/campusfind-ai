"""Claim repository.

Two projections exist on purpose:
* ``PUBLIC_COLS``  – safe for the claimant's own views (no private answers echoed in lists)
* ``ADMIN_COLS``   – includes the private verification answers; used ONLY by admin routes
"""
from __future__ import annotations

from ..connection import execute, query_all, query_one, query_value, utcnow

PUBLIC_COLS = """
    c.id, c.found_item_id, c.claimant_id, c.match_id, c.lost_item_id, c.status,
    c.reviewed_at, c.created_at,
    fi.title AS item_title, fi.image_path AS item_image, fi.category AS item_category,
    fi.status AS item_status, fi.user_id AS finder_id,
    u.full_name AS claimant_name, u.email AS claimant_email, u.student_id AS claimant_student_id
"""
ADMIN_COLS = PUBLIC_COLS + """,
    c.identifying_details, c.unique_marks, c.contents_description, c.proof_note, c.admin_notes,
    fi.private_details AS finder_private_details, fi.description AS item_description,
    fi.color AS item_color, fi.brand AS item_brand,
    m.overall_score AS match_score, rv.full_name AS reviewer_name
"""
FROM = """
FROM claims c
JOIN items fi ON fi.id = c.found_item_id
JOIN users u ON u.id = c.claimant_id
LEFT JOIN matches m ON m.id = c.match_id
LEFT JOIN users rv ON rv.id = c.reviewed_by
"""


def create(found_item_id: int, claimant_id: int, identifying_details: str, unique_marks: str | None,
           contents_description: str | None, proof_note: str | None, match_id: int | None,
           lost_item_id: int | None) -> int:
    return execute(
        """INSERT INTO claims (found_item_id, claimant_id, identifying_details, unique_marks,
                               contents_description, proof_note, match_id, lost_item_id)
           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
        (found_item_id, claimant_id, identifying_details, unique_marks, contents_description,
         proof_note, match_id, lost_item_id),
    )


def get_public(claim_id: int):
    return query_one(f"SELECT {PUBLIC_COLS} {FROM} WHERE c.id = ?", (claim_id,))


def get_admin(claim_id: int):
    return query_one(f"SELECT {ADMIN_COLS} {FROM} WHERE c.id = ?", (claim_id,))


def for_claimant(user_id: int):
    return query_all(f"SELECT {PUBLIC_COLS} {FROM} WHERE c.claimant_id = ? ORDER BY c.created_at DESC",
                     (user_id,))


def pending_for_item_and_user(found_item_id: int, user_id: int):
    return query_one(
        "SELECT id FROM claims WHERE found_item_id = ? AND claimant_id = ? AND status = 'pending'",
        (found_item_id, user_id),
    )


def active_for_item(found_item_id: int):
    return query_all(
        f"SELECT {PUBLIC_COLS} {FROM} WHERE c.found_item_id = ? AND c.status IN ('pending','approved')",
        (found_item_id,),
    )


def list_admin(status: str | None = None, limit: int = 50, offset: int = 0):
    where, params = "1=1", []
    if status:
        where, params = "c.status = ?", [status]
    total = query_value(f"SELECT COUNT(*) FROM claims c WHERE {where}", params, default=0)
    rows = query_all(
        f"""SELECT {PUBLIC_COLS}, m.overall_score AS match_score {FROM} WHERE {where}
            ORDER BY CASE c.status WHEN 'pending' THEN 0 WHEN 'approved' THEN 1 ELSE 2 END,
                     c.created_at DESC LIMIT ? OFFSET ?""",
        params + [limit, offset],
    )
    return rows, total


def set_status(claim_id: int, status: str, reviewer_id: int | None, admin_notes: str | None = None,
               conn=None, commit: bool = True) -> None:
    execute(
        """UPDATE claims SET status = ?, reviewed_by = COALESCE(?, reviewed_by),
                  admin_notes = COALESCE(?, admin_notes), reviewed_at = ? WHERE id = ?""",
        (status, reviewer_id, admin_notes, utcnow(), claim_id), conn=conn, commit=commit,
    )


def reject_other_pending(found_item_id: int, except_claim_id: int, reviewer_id: int, conn=None):
    rows = query_all(
        "SELECT id, claimant_id FROM claims WHERE found_item_id = ? AND status = 'pending' AND id != ?",
        (found_item_id, except_claim_id), conn=conn,
    )
    for r in rows:
        set_status(r["id"], "rejected", reviewer_id,
                   "Another claim for this item was verified and approved.", conn=conn, commit=False)
    return rows


def count(status: str | None = None) -> int:
    if status:
        return query_value("SELECT COUNT(*) FROM claims WHERE status = ?", (status,), default=0)
    return query_value("SELECT COUNT(*) FROM claims", default=0)
