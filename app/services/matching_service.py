"""AI matching pipeline: index an item (embeddings) and match it against the opposite type.

Flow for a newly saved / edited report:
    1. Build item text -> Sentence Transformer embedding (384-d)
    2. If a photo exists -> MobileNetV2 embedding (1280-d)
    3. Load open candidates of the opposite type (other users only)
    4. Vectorised cosine similarity (text, image) + category matrix + location distance
    5. Calibrate, combine with weights (renormalising missing factors)
    6. Upsert matches above threshold, drop stale ones below threshold
    7. Notify owners of new strong matches
"""
from __future__ import annotations

import logging
from datetime import date, timedelta

import numpy as np
from flask import current_app, url_for

from ..ai import model_registry
from ..ai.image_encoder import encode_image
from ..ai.model_registry import IMAGE_DIM, TEXT_DIM, ModelUnavailable
from ..ai.scoring import build_score
from ..ai.similarity import calibrate, cosine_many, from_blob, location_similarity, to_blob
from ..ai.text_encoder import build_item_text, encode_one
from ..database.connection import execute, query_value, transaction
from ..database.repositories import items as items_repo
from ..database.repositories import matches as matches_repo
from . import notification_service, reference_data, upload_service

log = logging.getLogger("campusfind.matching")


def embedding_version() -> str:
    return f"text={model_registry.text_model_name()};image={current_app.config['IMAGE_MODEL_NAME']}"


def index_item(item_id: int) -> dict:
    """Compute and store embeddings. Returns which modalities succeeded."""
    item = items_repo.get(item_id)
    if item is None:
        return {"text": False, "image": False, "error": "not found"}
    result = {"text": False, "image": False, "image_error": None, "error": None}
    text_vec = image_vec = None
    try:
        text_vec = encode_one(build_item_text(item["title"], item["category"], item["color"],
                                              item["brand"], item["description"]))
        result["text"] = True
    except ModelUnavailable as exc:
        result["error"] = str(exc)
    if item["image_path"]:
        path = upload_service.absolute_path(item["image_path"])
        if path:
            try:
                image_vec = encode_image(path)
                result["image"] = True
            except ModelUnavailable as exc:
                result["image_error"] = str(exc)
            except Exception as exc:  # corrupt image etc. — never block the report
                log.warning("Image embedding failed for item %s: %s", item_id, exc)
                result["image_error"] = "Image could not be analysed."
    items_repo.set_embeddings(item_id, to_blob(text_vec), to_blob(image_vec), embedding_version())
    return result


def _coords(row) -> tuple[float, float] | None:
    if row["latitude"] is not None and row["longitude"] is not None:
        return (row["latitude"], row["longitude"])
    if row["location_lat"] is not None and row["location_lng"] is not None:
        return (row["location_lat"], row["location_lng"])
    return None


def _date_compatible(lost_date: str, found_date: str, tolerance_days: int) -> bool:
    """A found item cannot have been found (much) before it was lost."""
    try:
        lost_d, found_d = date.fromisoformat(lost_date), date.fromisoformat(found_date)
    except (TypeError, ValueError):
        return True
    return found_d >= lost_d - timedelta(days=tolerance_days)


def score_against_candidates(item, candidates) -> list[tuple[int, dict]]:
    """Return [(candidate_id, score_dict)] for every compatible candidate (no threshold)."""
    cfg = current_app.config
    weights, cal = cfg["MATCH_WEIGHTS"], cfg["CALIBRATION"]
    tol = cfg["MATCH_DATE_TOLERANCE_DAYS"]

    q_text = from_blob(item["text_embedding"], TEXT_DIM)
    if q_text is None:
        return []
    q_img = from_blob(item["image_embedding"], IMAGE_DIM)

    usable = []
    for c in candidates:
        lost, found = (item, c) if item["type"] == "lost" else (c, item)
        if not _date_compatible(lost["event_date"], found["event_date"], tol):
            continue
        t = from_blob(c["text_embedding"], TEXT_DIM)
        if t is None:
            continue
        usable.append((c, t, from_blob(c["image_embedding"], IMAGE_DIM)))
    if not usable:
        return []

    text_raw = cosine_many(q_text, np.stack([u[1] for u in usable]))

    img_raw = {}
    if q_img is not None:
        with_img = [(i, u[2]) for i, u in enumerate(usable) if u[2] is not None]
        if with_img:
            sims = cosine_many(q_img, np.stack([v for _, v in with_img]))
            img_raw = {idx: float(s) for (idx, _), s in zip(with_img, sims)}

    q_coords = _coords(item)
    results = []
    for idx, (c, _, _) in enumerate(usable):
        t_raw = float(text_raw[idx])
        i_raw = img_raw.get(idx)
        loc_score, dist = location_similarity(item["location_id"], q_coords, c["location_id"], _coords(c),
                                              cfg["LOCATION_DECAY_METERS"])
        score = build_score(
            text=calibrate(t_raw, **cal["text"]),
            image=calibrate(i_raw, **cal["image"]) if i_raw is not None else None,
            category=reference_data.category_similarity(item["category"], c["category"]),
            location=loc_score,
            weights=weights,
            raw={"text_cosine": round(t_raw, 4),
                 "image_cosine": round(i_raw, 4) if i_raw is not None else None,
                 "distance_m": round(dist, 1) if dist is not None else None},
        )
        results.append((c["id"], score.as_dict()))
    results.sort(key=lambda r: r[1]["overall"], reverse=True)
    return results


def run_matching(item_id: int, notify: bool = True) -> list[dict]:
    item = items_repo.get_with_embeddings(item_id)
    if item is None or item["status"] not in ("open", "matched"):
        return []
    opposite = "found" if item["type"] == "lost" else "lost"
    candidates = items_repo.matching_candidates(opposite, item["user_id"])
    scored = score_against_candidates(item, candidates)

    threshold = current_app.config["MATCH_THRESHOLD"]
    top_k = current_app.config["MATCH_TOP_K"]
    above = [(cid, s) for cid, s in scored if s["overall"] >= threshold][:top_k]
    below_ids = [cid for cid, s in scored if s["overall"] < threshold]

    created = []
    with transaction() as conn:
        for cid, s in above:
            lost_id, found_id = (item_id, cid) if item["type"] == "lost" else (cid, item_id)
            match_id, is_new = matches_repo.upsert(lost_id, found_id, s, conn=conn)
            if is_new:
                created.append({"match_id": match_id, "lost_id": lost_id, "found_id": found_id,
                                "overall": s["overall"]})
        for cid in below_ids:
            lost_id, found_id = (item_id, cid) if item["type"] == "lost" else (cid, item_id)
            execute("DELETE FROM matches WHERE lost_item_id = ? AND found_item_id = ? AND status = 'suggested'",
                    (lost_id, found_id), conn=conn, commit=False)

    touched = {item_id} | {cid for cid, _ in above} | set(below_ids)
    for iid in touched:
        refresh_item_status(iid)

    if notify:
        _notify_new_matches(created)
    return created


def _notify_new_matches(created: list[dict]) -> None:
    from flask import has_request_context

    notify_threshold = current_app.config["MATCH_NOTIFY_THRESHOLD"]
    for m in created:
        if m["overall"] < notify_threshold:
            continue
        lost, found = items_repo.get(m["lost_id"]), items_repo.get(m["found_id"])
        pct = round(m["overall"] * 100)
        match_url = url_for("matches.detail", match_id=m["match_id"]) if has_request_context() else f"/matches/{m['match_id']}"
        item_url = url_for("items.detail", item_id=found["id"]) if has_request_context() else f"/items/{found['id']}"
        notification_service.notify(
            lost["user_id"], "match", f"Potential match found ({pct}%)",
            f"A found report \u201c{found['title']}\u201d may be your lost \u201c{lost['title']}\u201d.",
            match_url,
        )
        notification_service.notify(
            found["user_id"], "match", f"Your found item may have an owner ({pct}%)",
            f"\u201c{found['title']}\u201d resembles a lost report. Admins will verify any claim.",
            item_url,
        )


def refresh_item_status(item_id: int) -> None:
    """open <-> matched depending on whether active matches exist."""
    item = items_repo.get(item_id)
    if item is None or item["status"] not in ("open", "matched"):
        return
    active = query_value(
        """SELECT COUNT(*) FROM matches WHERE (lost_item_id = ? OR found_item_id = ?)
           AND status IN ('suggested', 'confirmed')""", (item_id, item_id), default=0)
    new_status = "matched" if active else "open"
    if new_status != item["status"]:
        items_repo.set_status(item_id, new_status)


def process_item(item_id: int, notify: bool = True) -> dict:
    """Index + match. Never raises: failures are reported, not hidden behind fake scores."""
    summary = {"indexed": None, "new_matches": 0, "error": None}
    try:
        summary["indexed"] = index_item(item_id)
        if summary["indexed"].get("text"):
            summary["new_matches"] = len(run_matching(item_id, notify=notify))
        else:
            summary["error"] = summary["indexed"].get("error") or "Text model unavailable"
    except Exception as exc:  # pragma: no cover - defensive
        log.exception("Matching failed for item %s", item_id)
        summary["error"] = str(exc)
    return summary


def rebuild_all(notify: bool = False) -> dict:
    ids = items_repo.all_ids_for_reindex()
    stats = {"items": len(ids), "text": 0, "image": 0, "matches": 0}
    for iid in ids:
        r = index_item(iid)
        stats["text"] += int(bool(r.get("text")))
        stats["image"] += int(bool(r.get("image")))
    for iid in ids:
        stats["matches"] += len(run_matching(iid, notify=notify))
    return stats


def ai_search(query: str, item_type: str | None = None, category: str | None = None,
              location_id: int | None = None, limit: int = 10, min_score: float = 0.25) -> list[tuple[int, float]]:
    """Semantic search over item text embeddings. Returns [(item_id, raw_cosine)]."""
    pool = items_repo.semantic_pool(item_type, category, location_id)
    if not pool:
        return []
    q = encode_one(query)
    vecs, ids = [], []
    for row in pool:
        v = from_blob(row["text_embedding"], TEXT_DIM)
        if v is not None:
            vecs.append(v)
            ids.append(row["id"])
    if not vecs:
        return []
    sims = cosine_many(q, np.stack(vecs))
    ranked = sorted(zip(ids, sims.tolist()), key=lambda p: p[1], reverse=True)
    return [(i, s) for i, s in ranked if s >= min_score][:limit]
