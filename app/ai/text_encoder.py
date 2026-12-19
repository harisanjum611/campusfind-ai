"""Semantic text embeddings with Sentence Transformers."""
from __future__ import annotations

import numpy as np

from .model_registry import TEXT_DIM, get_text_model


def build_item_text(title: str, category: str | None = None, color: str | None = None,
                    brand: str | None = None, description: str | None = None) -> str:
    """Compose the text that represents an item semantically.

    Structured attributes are included so that e.g. "black Samsung phone" in one report
    aligns with category/colour/brand fields of another. Location is deliberately left out
    because it is scored as a separate factor.
    """
    parts = [title.strip().rstrip(".") + "."]
    if category:
        parts.append(f"Category: {category}.")
    if color:
        parts.append(f"Colour: {color}.")
    if brand:
        parts.append(f"Brand: {brand}.")
    if description:
        parts.append(description.strip())
    return " ".join(parts)


def encode(texts: list[str]) -> np.ndarray:
    """Return L2-normalised float32 embeddings, shape (n, 384)."""
    if not texts:
        return np.zeros((0, TEXT_DIM), dtype=np.float32)
    model = get_text_model()
    vectors = model.encode(texts, batch_size=32, convert_to_numpy=True,
                           normalize_embeddings=True, show_progress_bar=False)
    return vectors.astype(np.float32)


def encode_one(text: str) -> np.ndarray:
    return encode([text])[0]
