"""Lightweight NLU for the AI Campus Assistant.

Intent detection = semantic nearest-example classification with the same
Sentence Transformer used for matching, combined with keyword rules. If the
model is unavailable it degrades to keyword rules only.
"""
from __future__ import annotations

import re
import threading

import numpy as np

from ..model_registry import ModelUnavailable
from ..text_encoder import encode

INTENT_EXAMPLES: dict[str, list[str]] = {
    "report_lost": [
        "I lost my wallet", "I lost my black wallet near the library", "I can't find my phone anywhere",
        "my bag is missing", "I left my keys somewhere on campus", "I misplaced my laptop",
        "has anyone seen my water bottle", "I think I dropped my ID card in the cafeteria",
        "my airpods went missing yesterday", "help me find my lost umbrella",
    ],
    "search_found": [
        "show me found mobile phones", "list found items", "has anyone found a wallet",
        "any found keys in the cafeteria", "what items were found today", "show found bags near the gym",
        "found laptops", "show me recently found items", "are there any found ID cards",
    ],
    "search_lost": [
        "show lost items", "what have people lost recently", "list lost reports near the library",
        "show me lost phones", "which items are reported lost", "lost items in the hostel",
    ],
    "report_found": [
        "I found a phone", "I picked up a wallet in the library", "I found keys near the gym, what do I do",
        "someone left a bag in the classroom", "I have found an ID card", "I found a lost item",
    ],
    "my_status": [
        "what is the status of my claim", "do I have any matches", "show my reports",
        "any updates on my lost item", "how many points do I have", "check my claims",
    ],
    "faq": [
        "how can I claim my lost item", "what is the claim process", "how do reward points work",
        "how does the AI matching work", "where do I collect my item", "who can see my claim answers",
        "how do I report a lost item", "how do I report a found item", "what are badges",
    ],
    "greeting": ["hi", "hello", "hey there", "good morning", "hello assistant", "what can you do"],
    "thanks": ["thank you", "thanks a lot", "great, thanks", "that helped, thank you"],
}

KEYWORD_RULES: list[tuple[str, re.Pattern]] = [
    ("faq", re.compile(r"\b(how (do|can|to)|what is|what are|explain|process|procedure|where do i collect|who can see)\b.*\b(claim|reward|points|badge|match|collect|report|privacy|work)", re.I)),
    ("my_status", re.compile(r"\b(my (claims?|reports?|matches|points|status|items)|status of my)\b", re.I)),
    ("report_found", re.compile(r"\bi (have )?(found|picked up|came across)\b", re.I)),
    ("report_lost", re.compile(r"\b(i (have )?(lost|misplaced|dropped|left)|can'?t find my|missing my|my \w+( \w+)? (is|are|went) missing)\b", re.I)),
    ("search_found", re.compile(r"\b(found (items?|\w+s)\b|show (me )?(all )?found|any(one)? found|has anyone found)", re.I)),
    ("search_lost", re.compile(r"\b(show (me )?(all )?lost|lost (items|reports)|what (have|did) (people|students) lose)\b", re.I)),
    ("greeting", re.compile(r"^\s*(hi|hello|hey|good (morning|afternoon|evening)|salam|assalam)\b[\s!.]*$", re.I)),
    ("thanks", re.compile(r"^\s*(thanks|thank you|thx|great thanks)\b", re.I)),
]


class IntentClassifier:
    def __init__(self, examples: dict[str, list[str]] | None = None):
        self.examples = examples or INTENT_EXAMPLES
        self._labels: list[str] = []
        self._matrix: np.ndarray | None = None
        self._lock = threading.Lock()

    def _ensure_index(self) -> bool:
        if self._matrix is not None:
            return True
        with self._lock:
            if self._matrix is None:
                labels, texts = [], []
                for label, phrases in self.examples.items():
                    for p in phrases:
                        labels.append(label)
                        texts.append(p)
                try:
                    self._matrix = encode(texts)
                except ModelUnavailable:
                    return False
                self._labels = labels
        return True

    def keyword_intent(self, text: str) -> str | None:
        for label, pattern in KEYWORD_RULES:
            if pattern.search(text):
                return label
        return None

    def classify(self, text: str) -> tuple[str, float, dict]:
        """Return (intent, confidence, per-intent semantic scores)."""
        keyword = self.keyword_intent(text)
        scores: dict[str, float] = {}
        if self._ensure_index():
            q = encode([text])[0]
            sims = self._matrix @ q
            for label, s in zip(self._labels, sims.tolist()):
                scores[label] = max(scores.get(label, -1.0), s)
        if scores:
            best = max(scores, key=scores.get)
            best_score = scores[best]
            # A keyword hit wins unless semantics strongly disagree.
            if keyword and (scores.get(keyword, 0) >= best_score - 0.12):
                return keyword, max(scores.get(keyword, 0.0), 0.6), scores
            if best_score < 0.35:
                return (keyword or "fallback"), best_score, scores
            return best, best_score, scores
        return (keyword or "fallback"), (0.6 if keyword else 0.0), scores


_classifier = IntentClassifier()


def classify(text: str) -> tuple[str, float, dict]:
    return _classifier.classify(text)
