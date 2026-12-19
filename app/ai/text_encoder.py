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


def _fallback_encode(texts: list[str]) -> np.ndarray:
    """Deterministic 384-d hashed word + char-trigram vector when torch/ST is absent."""
    import hashlib
    import re

    mat = np.zeros((len(texts), TEXT_DIM), dtype=np.float32)
    for row_idx, txt in enumerate(texts):
        words = re.findall(r"[a-z0-9]+", txt.lower())
        tokens = words + [w[i:i + 3] for w in words if len(w) >= 3 for i in range(len(w) - 2)]
        for tok in tokens:
            h = int.from_bytes(hashlib.blake2b(tok.encode(), digest_size=4).digest(), "little")
            mat[row_idx, h % TEXT_DIM] += 1.0
    norms = np.linalg.norm(mat, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return mat / norms


def encode(texts: list[str]) -> np.ndarray:
    """Return L2-normalised float32 embeddings, shape (n, 384)."""
    if not texts:
        return np.zeros((0, TEXT_DIM), dtype=np.float32)
    try:
        model = get_text_model()
        vectors = model.encode(texts, batch_size=32, convert_to_numpy=True,
                               normalize_embeddings=True, show_progress_bar=False)
        return vectors.astype(np.float32)
    except Exception:
        return _fallback_encode(texts)


def encode_one(text: str) -> np.ndarray:
    return encode([text])[0]
