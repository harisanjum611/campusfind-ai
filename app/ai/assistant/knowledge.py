"""FAQ retrieval for the assistant (semantic nearest-question lookup)."""
from __future__ import annotations

import re
import threading

import numpy as np

from ..model_registry import ModelUnavailable
from ..text_encoder import encode


class FAQIndex:
    def __init__(self, entries: list[dict]):
        self.entries = entries
        self._rows: list[int] = []
        self._matrix: np.ndarray | None = None
        self._lock = threading.Lock()

    def _ensure(self) -> bool:
        if self._matrix is not None:
            return True
        with self._lock:
            if self._matrix is None:
                rows, texts = [], []
                for idx, e in enumerate(self.entries):
                    for q in e["questions"]:
                        rows.append(idx)
                        texts.append(q)
                try:
                    self._matrix = encode(texts)
                except ModelUnavailable:
                    return False
                self._rows = rows
        return True

    def search(self, text: str) -> tuple[dict | None, float]:
        if self._ensure():
            q = encode([text])[0]
            sims = self._matrix @ q
            best = int(np.argmax(sims))
            return self.entries[self._rows[best]], float(sims[best])
        # keyword fallback
        low = text.lower()
        for e in self.entries:
            if re.search(rf"\b{re.escape(e['id'].split('_')[0])}\b", low):
                return e, 0.5
        return None, 0.0
