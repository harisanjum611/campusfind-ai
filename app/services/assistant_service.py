"""AI Campus Assistant orchestration: NLU -> real DB retrieval -> grounded reply."""
from __future__ import annotations

from flask import current_app, url_for

from ..ai.assistant import entities as entity_mod
from ..ai.assistant import intents
from ..ai.assistant.knowledge import FAQIndex
from ..ai.assistant.responder import AssistantContext, build_responder
from ..ai.model_registry import ModelUnavailable
from ..database.repositories import claims as claims_repo
from ..database.repositories import items as items_repo
from ..database.repositories import matches as matches_repo
from ..database.repositories import misc as misc_repo
from . import matching_service, reference_data

_faq_index: FAQIndex | None = None

DEFAULT_SUGGESTIONS = ["I lost my black wallet near the library", "Show me found mobile phones",
                       "How can I claim my lost item?", "What's the status of my claims?"]


def _faq() -> FAQIndex:
    global _faq_index
    if _faq_index is None:
        _faq_index = FAQIndex(reference_data.faq_entries())
    return _faq_index


def item_card(row, score: float | None = None) -> dict:
    """Public-safe projection of an item for chat cards."""
    return {
        "id": row["id"], "type": row["type"], "title": row["title"], "category": row["category"],
        "color": row["color"], "status": row["status"], "event_date": row["event_date"],
        "location_name": row["location_name"],
        "image_url": url_for("uploads.item_image", item_id=row["id"]) if row["image_path"] else None,
        "url": url_for("items.detail", item_id=row["id"]),
        "icon": reference_data.category_icon(row["category"]),
        "relevance": round(score * 100) if score is not None else None,
    }


def _retrieve(message: str, item_type: str, ent: entity_mod.Entities, limit: int = 5) -> list[dict]:
    """Semantic retrieval with strict category filter and soft location/colour/date boosts."""
    try:
        ranked = matching_service.ai_search(message, item_type=item_type, category=ent.category,
                                            limit=40, min_score=0.2 if ent.category else 0.3)
    except ModelUnavailable:
        ranked = []
    if not ranked:
        # Keyword/structured fallback using SQL filters only (still real data).
        if not ent.category and not ent.location_id:
            return []
        rows, _ = items_repo.search(item_type=item_type, category=ent.category, location_id=ent.location_id,
                                    statuses=["open", "matched"], date_from=ent.date_from, limit=limit)
        return [item_card(r) for r in rows]

    rows = {r["id"]: r for r in items_repo.get_many([i for i, _ in ranked])}
    scored = []
    for item_id, sim in ranked:
        row = rows.get(item_id)
        if row is None:
            continue
        if ent.date_from and row["event_date"] < ent.date_from:
            continue
        s = sim
        if ent.location_id and row["location_id"] == ent.location_id:
            s += 0.08
        if ent.color and row["color"] and ent.color in row["color"].lower():
            s += 0.06
        scored.append((row, min(s, 1.0)))
    scored.sort(key=lambda p: p[1], reverse=True)
    return [item_card(r, s) for r, s in scored[:limit]]


def _describe_filters(ent: entity_mod.Entities) -> str:
    bits = []
    if ent.color:
        bits.append(ent.color)
    bits.append((ent.category or "item").lower() + ("s" if not ent.category else ""))
    text = " ".join(bits)
    if ent.location_name:
        text += f" near {ent.location_name}"
    if ent.date_label:
        text += f" {ent.date_label}"
    return text


def _user_status(user) -> dict:
    my_items, _ = items_repo.search(user_id=user.id, limit=100)
    claims = claims_repo.for_claimant(user.id)
    return {
        "lost_open": sum(1 for i in my_items if i["type"] == "lost" and i["status"] in ("open", "matched")),
        "found_open": sum(1 for i in my_items if i["type"] == "found" and i["status"] in ("open", "matched")),
        "matches": matches_repo.count_for_owner(user.id),
        "claims": {s: sum(1 for c in claims if c["status"] == s) for s in ("pending", "approved", "rejected", "returned")},
        "points": user.total_points,
        "recent_claims": [{"title": c["item_title"], "status": c["status"]} for c in claims[:3]],
    }


def answer(message: str, user) -> dict:
    message = message.strip()[:500]
    intent, confidence, _ = intents.classify(message)
    locations = [(r["id"], r["name"]) for r in misc_repo.list_locations()]
    ent = entity_mod.extract(message, reference_data.synonym_index(), reference_data.colors(), locations)

    # Searching for items is pointless without any item clue; treat generic "found/lost" questions as FAQ.
    faq_entry, faq_score = _faq().search(message)
    if intent in ("fallback",) and faq_score >= 0.5:
        intent = "faq"

    items: list[dict] = []
    actions: list[dict] = []
    suggestions: list[str] = []
    faq_answer = None
    status = None
    lines: list[str] = []

    if intent in ("report_lost", "search_found"):
        items = _retrieve(message, "found", ent)
        what = _describe_filters(ent)
        if intent == "report_lost":
            lines.append(f"I'm sorry about your {(ent.category or 'item').lower()}. "
                         "I searched the **found-item reports** in our database.")
        if items:
            lines.append(f"Here {'is' if len(items) == 1 else 'are'} **{len(items)}** found report"
                         f"{'s' if len(items) != 1 else ''} that look relevant to *{what}* "
                         "(ranked by semantic similarity):")
            lines.append("If one of them is yours, open it and click **Claim this item** — "
                         "an admin will verify your ownership.")
        else:
            lines.append(f"There are **no open found reports** matching *{what}* right now.")
            lines.append("I recommend filing a lost report — the AI engine will compare it with every new found "
                         "report and notify you instantly when a potential match appears.")
        if intent == "report_lost":
            actions.append({"label": "Report lost item", "url": url_for("items.report", item_type="lost"),
                            "icon": "file-plus"})
        actions.append({"label": "Open campus map", "url": url_for("map.index"), "icon": "map"})
        suggestions = ["How can I claim my lost item?", "Show my matches"]

    elif intent in ("search_lost", "report_found"):
        items = _retrieve(message, "lost", ent)
        what = _describe_filters(ent)
        if intent == "report_found":
            lines.append("Thank you for helping a fellow student! 🙌 Please submit a **found report** and hand the "
                         "item to the Lost & Found desk. You'll earn **10 points**, plus **50** when it's returned.")
        if items:
            lines.append(f"These **lost reports** may relate to *{what}*:")
        else:
            lines.append(f"I couldn't find open lost reports matching *{what}*.")
        if intent == "report_found":
            actions.append({"label": "Report found item", "url": url_for("items.report", item_type="found"),
                            "icon": "hand-helping"})
        suggestions = ["How do reward points work?", "Show me found items"]

    elif intent == "my_status":
        status = _user_status(user)
        c = status["claims"]
        lines.append(f"Here's your current status, {user.first_name}:")
        lines.append(f"• Open lost reports: **{status['lost_open']}**\n• Open found reports: **{status['found_open']}**"
                     f"\n• AI matches for your lost items: **{status['matches']}**"
                     f"\n• Claims — pending **{c['pending']}**, approved **{c['approved']}**, "
                     f"rejected **{c['rejected']}**, returned **{c['returned']}**"
                     f"\n• Reward points: **{status['points']}**")
        for rc in status["recent_claims"]:
            lines.append(f"Latest claim: *{rc['title']}* — {rc['status']}.")
        actions += [{"label": "My matches", "url": url_for("matches.index"), "icon": "sparkles"},
                    {"label": "My claims", "url": url_for("claims.my_claims"), "icon": "shield-check"}]

    elif intent == "faq" and faq_entry:
        faq_answer = faq_entry["answer"]
        lines.append(faq_answer)
        if faq_entry["id"] == "claim_process":
            actions.append({"label": "Browse found items", "url": url_for("items.browse", type="found"),
                            "icon": "search"})
        suggestions = ["Show me found mobile phones", "How do reward points work?"]

    elif intent == "greeting":
        lines.append(f"Hi {user.first_name}! 👋 I'm the **CampusFind AI Assistant**. I can search real lost and found "
                     "reports, help you locate items on the campus map, check your matches and claims, and explain "
                     "how claiming and rewards work.")
        suggestions = DEFAULT_SUGGESTIONS

    elif intent == "thanks":
        lines.append("You're welcome! Good luck — I'll be here if you need anything else. 💚")

    else:
        lines.append("I'm not sure I understood that. I can help you **search found or lost items** "
                     "(e.g. *\"I lost my blue backpack in the Engineering Block\"*), **check your matches/claims**, "
                     "or **explain the claim process**.")
        suggestions = DEFAULT_SUGGESTIONS

    ctx = AssistantContext(message=message, intent=intent, entities=ent.as_dict(), items=items,
                           faq_answer=faq_answer, user_status=status, user_name=user.first_name,
                           draft="\n\n".join(lines))
    reply = build_responder(current_app.config).generate(ctx)
    return {
        "reply": reply, "intent": intent, "confidence": round(float(confidence), 3),
        "entities": {k: v for k, v in ent.as_dict().items() if k in ("category", "color", "location_name", "date_label") and v},
        "items": items, "actions": actions, "suggestions": suggestions,
    }
