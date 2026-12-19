"""Static reference data: categories, related-category matrix, colours, campus config."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


@lru_cache(maxsize=1)
def _categories_doc() -> dict:
    return json.loads((DATA_DIR / "categories.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def campus_config() -> dict:
    return json.loads((DATA_DIR / "campus.json").read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def faq_entries() -> list[dict]:
    return json.loads((DATA_DIR / "faq.json").read_text(encoding="utf-8"))


def categories() -> list[dict]:
    return _categories_doc()["categories"]


def category_names() -> list[str]:
    return [c["name"] for c in categories()]


def category_icon(name: str | None) -> str:
    for c in categories():
        if c["name"] == name:
            return c["icon"]
    return "package"


def is_valid_category(name: str | None) -> bool:
    return name in category_names()


def colors() -> list[str]:
    return _categories_doc()["colors"]


@lru_cache(maxsize=1)
def _related_matrix() -> dict[frozenset, float]:
    return {frozenset((a, b)): float(score) for a, b, score in _categories_doc()["related"]}


def category_similarity(a: str | None, b: str | None) -> float | None:
    """1.0 for identical, configured partial score for related, 0.0 otherwise.

    Returns None when either category is unknown/missing (factor then excluded).
    """
    if not a or not b:
        return None
    if a == b:
        return 1.0
    if a == "Other" or b == "Other":
        # "Other" is a catch-all; treat as weakly compatible with everything.
        return 0.25
    return _related_matrix().get(frozenset((a, b)), 0.0)


@lru_cache(maxsize=1)
def synonym_index() -> list[tuple[str, str]]:
    """(phrase, category) pairs sorted longest-first for greedy matching."""
    pairs = []
    for c in categories():
        pairs.append((c["name"].lower(), c["name"]))
        for s in c["synonyms"]:
            pairs.append((s.lower(), c["name"]))
    pairs.sort(key=lambda p: len(p[0]), reverse=True)
    return pairs


ITEM_STATUSES = ["open", "matched", "claimed", "returned", "closed"]
LOCATION_KINDS = ["academic", "library", "hostel", "cafeteria", "sports", "admin", "parking", "outdoor", "other"]
