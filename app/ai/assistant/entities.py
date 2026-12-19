"""Entity extraction: category, colour, campus location and relative dates."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher

STOPWORDS = {"the", "a", "an", "near", "at", "in", "on", "my", "of", "block", "building", "hall", "area",
             "main", "center", "centre", "campus"}


@dataclass
class Entities:
    category: str | None = None
    color: str | None = None
    location_id: int | None = None
    location_name: str | None = None
    date_from: str | None = None
    date_label: str | None = None
    keywords: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return self.__dict__.copy()


def extract_category(text: str, synonym_index: list[tuple[str, str]]) -> str | None:
    low = text.lower()
    for phrase, category in synonym_index:  # longest phrases first
        if re.search(rf"\b{re.escape(phrase)}\b", low):
            return category
    return None


def extract_color(text: str, colors: list[str]) -> str | None:
    low = text.lower()
    for c in colors:
        if re.search(rf"\b{re.escape(c)}\b", low):
            return "grey" if c == "gray" else c
    return None


def _tokens(s: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", s.lower()) if t not in STOPWORDS and len(t) > 2}


def extract_location(text: str, locations: list[tuple[int, str]]) -> tuple[int | None, str | None]:
    """Fuzzy-match campus location names from the real ``locations`` table."""
    low = text.lower()
    best, best_score = None, 0.0
    q_tokens = _tokens(low)
    for loc_id, name in locations:
        name_low = name.lower()
        if name_low in low:
            return loc_id, name
        n_tokens = _tokens(name_low)
        if not n_tokens:
            continue
        overlap = len(q_tokens & n_tokens) / len(n_tokens)
        fuzzy = max((SequenceMatcher(None, qt, nt).ratio() for qt in q_tokens for nt in n_tokens), default=0)
        score = max(overlap, fuzzy if fuzzy >= 0.85 else 0)
        if score > best_score:
            best, best_score = (loc_id, name), score
    if best and best_score >= 0.5:
        return best
    return None, None


def extract_date(text: str, today: date | None = None) -> tuple[str | None, str | None]:
    today = today or date.today()
    low = text.lower()
    if "today" in low or "this morning" in low or "tonight" in low:
        return today.isoformat(), "today"
    if "yesterday" in low or "last night" in low:
        return (today - timedelta(days=1)).isoformat(), "since yesterday"
    if "this week" in low or "few days" in low:
        return (today - timedelta(days=7)).isoformat(), "in the last 7 days"
    if "last week" in low:
        return (today - timedelta(days=14)).isoformat(), "in the last 2 weeks"
    if "this month" in low or "last month" in low:
        return (today - timedelta(days=31)).isoformat(), "in the last month"
    return None, None


def extract(text: str, synonym_index, colors, locations) -> Entities:
    ent = Entities()
    ent.category = extract_category(text, synonym_index)
    ent.color = extract_color(text, colors)
    ent.location_id, ent.location_name = extract_location(text, locations)
    ent.date_from, ent.date_label = extract_date(text)
    ent.keywords = sorted(_tokens(text))[:12]
    return ent
