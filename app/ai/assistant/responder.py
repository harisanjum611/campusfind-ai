"""Response generation.

``TemplateResponder`` (default) turns retrieved, real database facts into text.
``LLMResponder`` is an optional drop-in that rewrites the same grounded context
with an external LLM; it receives ONLY the retrieved records and must not add
items. Any LLM failure falls back to the template output.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field

log = logging.getLogger("campusfind.assistant")


@dataclass
class AssistantContext:
    message: str
    intent: str
    entities: dict
    items: list[dict] = field(default_factory=list)      # real DB rows (public fields only)
    faq_answer: str | None = None
    user_status: dict | None = None
    user_name: str | None = None
    draft: str = ""                                       # template text (grounded)


class ResponseGenerator:
    def generate(self, ctx: AssistantContext) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class TemplateResponder(ResponseGenerator):
    def generate(self, ctx: AssistantContext) -> str:
        return ctx.draft


class LLMResponder(ResponseGenerator):
    SYSTEM_PROMPT = (
        "You are CampusFind AI, a university lost-and-found assistant. Rewrite the DRAFT reply in a friendly,"
        " concise tone. Use ONLY the facts in DRAFT and ITEMS. Never invent items, IDs, locations, matches or"
        " claim outcomes. Never reveal private verification details."
    )

    def __init__(self, provider, fallback: ResponseGenerator | None = None):
        self.provider = provider
        self.fallback = fallback or TemplateResponder()

    def generate(self, ctx: AssistantContext) -> str:
        items_txt = "\n".join(
            f"- #{i['id']} [{i['type']}] {i['title']} | {i['category']} | {i.get('location_name') or 'unknown'}"
            f" | {i['event_date']}" for i in ctx.items
        ) or "(none)"
        prompt = f"USER: {ctx.message}\nINTENT: {ctx.intent}\nITEMS:\n{items_txt}\nDRAFT:\n{ctx.draft}"
        try:
            text = self.provider.complete(self.SYSTEM_PROMPT, prompt)
            return text.strip() or self.fallback.generate(ctx)
        except Exception as exc:  # network / quota / config errors
            log.warning("LLM provider failed, using template reply: %s", exc)
            return self.fallback.generate(ctx)


def build_responder(config) -> ResponseGenerator:
    from .llm_provider import build_provider

    provider = build_provider(config)
    return LLMResponder(provider) if provider else TemplateResponder()
