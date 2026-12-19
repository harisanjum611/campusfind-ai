"""AI Campus Assistant routes."""
from __future__ import annotations

import json

from flask import Blueprint, abort, jsonify, render_template, request
from flask_login import current_user, login_required

from ..database.repositories import items as items_repo
from ..database.repositories import misc as misc_repo
from ..extensions import limiter
from ..services import assistant_service
from ..services.validators import clean, parse_int

bp = Blueprint("assistant", __name__)


@bp.route("/assistant")
@login_required
def index():
    return render_template("assistant/index.html", conversations=misc_repo.list_conversations(current_user.id),
                           suggestions=assistant_service.DEFAULT_SUGGESTIONS)


@bp.route("/api/assistant/message", methods=["POST"])
@login_required
@limiter.limit("30 per minute")
def message():
    payload = request.get_json(silent=True) or {}
    text = clean(str(payload.get("message", "")), 500)
    if not text:
        return jsonify(error="Message is empty."), 400
    conv_id = parse_int(payload.get("conversation_id"))
    conv = misc_repo.get_conversation(conv_id, current_user.id) if conv_id else None
    if conv is None:
        conv_id = misc_repo.create_conversation(current_user.id, text[:60])
    result = assistant_service.answer(text, current_user)
    misc_repo.add_message(conv_id, "user", text)
    misc_repo.add_message(conv_id, "assistant", result["reply"], result["intent"], [i["id"] for i in result["items"]])
    result["conversation_id"] = conv_id
    return jsonify(result)


@bp.route("/api/assistant/conversations/<int:conv_id>")
@login_required
def conversation(conv_id):
    conv = misc_repo.get_conversation(conv_id, current_user.id)
    if conv is None:
        abort(404)
    messages = []
    for m in misc_repo.list_messages(conv_id):
        refs = json.loads(m["item_refs"] or "[]")
        # Re-hydrate cited items from the database (only those that still exist).
        cards = [assistant_service.item_card(r) for r in items_repo.get_many(refs)] if refs else []
        messages.append({"role": m["role"], "content": m["content"], "intent": m["intent"], "items": cards,
                         "created_at": m["created_at"]})
    return jsonify(id=conv_id, title=conv["title"], messages=messages)


@bp.route("/api/assistant/conversations/<int:conv_id>/delete", methods=["POST"])
@login_required
def delete_conversation(conv_id):
    misc_repo.delete_conversation(conv_id, current_user.id)
    return jsonify(ok=True)
