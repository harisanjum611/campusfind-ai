"""Weighted match scoring with renormalisation for missing factors.

    Overall = sum(w_i * s_i for available i) / sum(w_i for available i)

Default weights: text 0.45, image 0.30, category 0.15, location 0.10.
A factor is "available" when both items provide the information needed to
compute it (e.g. both have photos for the image factor).
"""
from __future__ import annotations

from dataclasses import dataclass, field

DEFAULT_WEIGHTS = {"text": 0.45, "image": 0.30, "category": 0.15, "location": 0.10}
FACTORS = ("text", "image", "category", "location")


@dataclass
class MatchScore:
    text: float | None
    image: float | None
    category: float | None
    location: float | None
    overall: float
    components: dict = field(default_factory=dict)  # factor -> effective weight
    raw: dict = field(default_factory=dict)          # factor -> raw (uncalibrated) value

    def as_dict(self) -> dict:
        return {
            "text": self.text, "image": self.image, "category": self.category,
            "location": self.location, "overall": self.overall,
            "components": self.components, "raw": self.raw,
        }


def combine(scores: dict[str, float | None], weights: dict[str, float] | None = None) -> tuple[float, dict]:
    """Combine factor scores. Returns (overall, effective_weights)."""
    weights = weights or DEFAULT_WEIGHTS
    available = {k: v for k, v in scores.items() if v is not None and weights.get(k, 0) > 0}
    total_w = sum(weights[k] for k in available)
    if total_w <= 0:
        return 0.0, {}
    effective = {k: weights[k] / total_w for k in available}
    overall = sum(effective[k] * min(max(available[k], 0.0), 1.0) for k in available)
    return float(round(overall, 6)), {k: round(v, 4) for k, v in effective.items()}


def build_score(text: float | None, image: float | None, category: float | None,
                location: float | None, weights: dict[str, float] | None = None,
                raw: dict | None = None) -> MatchScore:
    overall, components = combine(
        {"text": text, "image": image, "category": category, "location": location}, weights
    )
    return MatchScore(text=text, image=image, category=category, location=location,
                      overall=overall, components=components, raw=raw or {})
