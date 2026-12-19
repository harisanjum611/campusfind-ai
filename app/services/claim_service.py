"""Ownership claims & verification workflow.

pending --approve--> approved --mark_returned--> returned
   |                    |
   +--reject--> rejected +--reject (e.g. no-show)
   +--cancel (claimant)--> cancelled
"""
from __future__ import annotations

from flask import url_for

from ..database.connection import transaction
from ..database.repositories import claims as claims_repo
from ..database.repositories import items as items_repo
from ..database.repositories import matches as matches_repo
from . import matching_service, notification_service, reward_service, validators


class ClaimError(ValueError):
    pass


def submit(found_item_id: int, user, form, match_id: int | None = None) -> int:
    item = items_repo.get(found_item_id)
    if item is None or item["type"] != "found":
        raise ClaimError("Only found items can be claimed.")
    if item["status"] not in ("open", "matched"):
        raise ClaimError("This item is no longer available for claims.")
    if item["user_id"] == user.id:
        raise ClaimError("You can't claim an item you reported as found.")
    if claims_repo.pending_for_item_and_user(found_item_id, user.id):
        raise ClaimError("You already have a pending claim for this item.")

    data = validators.validate_claim(form)
    lost_item_id = None
    if match_id:
        match = matches_repo.get(match_id)
        if not match or match["found_item_id"] != found_item_id or match["lost_user_id"] != user.id:
            match_id = None  # ignore spoofed match ids
        else:
            lost_item_id = match["lost_item_id"]

    claim_id = claims_repo.create(found_item_id, user.id, data["identifying_details"], data["unique_marks"],
                                  data["contents_description"], data["proof_note"], match_id, lost_item_id)
    notification_service.notify_admins(
        "claim_submitted", "New ownership claim",
        f"{user.full_name} claimed \u201c{item['title']}\u201d. Verification required.",
        url_for("admin.claim_detail", claim_id=claim_id),
    )
    notification_service.notify(
        user.id, "system", "Claim submitted",
        f"Your claim for \u201c{item['title']}\u201d is pending admin verification.",
        url_for("claims.my_claims"),
    )
    return claim_id


def approve(claim_id: int, admin, notes: str | None = None) -> None:
    claim = claims_repo.get_admin(claim_id)
    if claim is None or claim["status"] != "pending":
        raise ClaimError("Only pending claims can be approved.")
    with transaction() as conn:
        claims_repo.set_status(claim_id, "approved", admin.id, notes, conn=conn, commit=False)
        items_repo.set_status(claim["found_item_id"], "claimed", conn=conn, commit=False)
        rejected = claims_repo.reject_other_pending(claim["found_item_id"], claim_id, admin.id, conn=conn)
    if claim["match_id"]:
        matches_repo.set_status(claim["match_id"], "confirmed", admin.id)
    notification_service.notify(
        claim["claimant_id"], "claim_approved", "Claim approved \u2705",
        f"Your ownership of \u201c{claim['item_title']}\u201d was verified. Collect it from the Lost & Found "
        "desk with your student ID." + (f" Note: {notes}" if notes else ""),
        url_for("claims.my_claims"),
    )
    for r in rejected:
        notification_service.notify(
            r["claimant_id"], "claim_rejected", "Claim not approved",
            f"Another claim for \u201c{claim['item_title']}\u201d was verified.", url_for("claims.my_claims"),
        )


def reject(claim_id: int, admin, notes: str | None = None) -> None:
    claim = claims_repo.get_admin(claim_id)
    if claim is None or claim["status"] not in ("pending", "approved"):
        raise ClaimError("This claim can't be rejected.")
    was_approved = claim["status"] == "approved"
    claims_repo.set_status(claim_id, "rejected", admin.id, notes)
    if was_approved:
        items_repo.set_status(claim["found_item_id"], "open")
        matching_service.refresh_item_status(claim["found_item_id"])
    if claim["match_id"]:
        matches_repo.set_status(claim["match_id"], "suggested", admin.id)
    notification_service.notify(
        claim["claimant_id"], "claim_rejected", "Claim not approved",
        f"Your claim for \u201c{claim['item_title']}\u201d could not be verified."
        + (f" Reason: {notes}" if notes else ""),
        url_for("claims.my_claims"),
    )


def mark_returned(claim_id: int, admin, notes: str | None = None) -> None:
    claim = claims_repo.get_admin(claim_id)
    if claim is None or claim["status"] != "approved":
        raise ClaimError("Only approved claims can be marked as returned.")
    with transaction() as conn:
        claims_repo.set_status(claim_id, "returned", admin.id, notes, conn=conn, commit=False)
        items_repo.set_status(claim["found_item_id"], "returned", conn=conn, commit=False)
        if claim["lost_item_id"]:
            items_repo.set_status(claim["lost_item_id"], "returned", conn=conn, commit=False)
    # Finder reward: once per found item (dedupe key), never to the claimant themself.
    if claim["finder_id"] != claim["claimant_id"]:
        reward_service.award(claim["finder_id"], "item_returned", f"item_returned:item:{claim['found_item_id']}",
                             item_id=claim["found_item_id"], claim_id=claim_id, note=claim["item_title"])
        notification_service.notify(
            claim["finder_id"], "item_returned", "An item you found was returned \U0001F389",
            f"\u201c{claim['item_title']}\u201d is back with its owner. Thank you!", url_for("student.rewards"),
        )
    notification_service.notify(
        claim["claimant_id"], "item_returned", "Item returned",
        f"\u201c{claim['item_title']}\u201d has been marked as returned to you.", url_for("claims.my_claims"),
    )


def cancel(claim_id: int, user) -> None:
    claim = claims_repo.get_public(claim_id)
    if claim is None or claim["claimant_id"] != user.id or claim["status"] != "pending":
        raise ClaimError("This claim can't be cancelled.")
    claims_repo.set_status(claim_id, "cancelled", None)
