"""Similarity primitives: cosine, calibration, location distance."""
from __future__ import annotations

import math

import numpy as np


def to_blob(vector: np.ndarray | None) -> bytes | None:
    if vector is None:
        return None
    return np.asarray(vector, dtype=np.float32).tobytes()


def from_blob(blob: bytes | None, dim: int) -> np.ndarray | None:
    if not blob:
        return None
    vec = np.frombuffer(blob, dtype=np.float32)
    if vec.shape[0] != dim:
        return None  # produced by a different model -> incompatible
    return vec


def cosine_many(query: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    """Cosine similarity between one vector and each row of a matrix."""
    if matrix.size == 0:
        return np.zeros((0,), dtype=np.float32)
    q = query / (np.linalg.norm(query) or 1.0)
    norms = np.linalg.norm(matrix, axis=1)
    norms[norms == 0] = 1.0
    return (matrix @ q) / norms


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    return float(cosine_many(a, b.reshape(1, -1))[0])


def calibrate(raw: float, floor: float, ceiling: float) -> float:
    """Linear rescale of a raw cosine value to [0, 1] using measured floor/ceiling."""
    if ceiling <= floor:
        return float(min(max(raw, 0.0), 1.0))
    return float(min(max((raw - floor) / (ceiling - floor), 0.0), 1.0))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6_371_000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def location_similarity(loc_a: int | None, coords_a: tuple[float, float] | None,
                        loc_b: int | None, coords_b: tuple[float, float] | None,
                        decay_m: float) -> tuple[float | None, float | None]:
    """Return (score, distance_m).

    * Both have coordinates           -> exp(-distance / decay)
      (if both are also tagged with the same campus location, at least 0.8)
    * Same campus location, no coords -> 1.0
    * Otherwise distance is unknown   -> None (factor excluded, weights renormalised)
    """
    same_place = bool(loc_a and loc_b and loc_a == loc_b)
    if coords_a and coords_b:
        d = haversine_m(coords_a[0], coords_a[1], coords_b[0], coords_b[1])
        score = math.exp(-d / decay_m)
        if same_place:
            score = max(score, 0.8)
        return float(min(max(score, 0.0), 1.0)), d
    if same_place:
        return 1.0, None
    return None, None
