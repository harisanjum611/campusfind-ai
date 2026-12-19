"""Measure raw cosine similarity distributions on sample matching vs non-matching pairs.

Run:  python scripts/calibrate.py
"""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from app.ai import model_registry  # noqa: E402
from app.ai.similarity import cosine  # noqa: E402
from app.ai.text_encoder import encode_one  # noqa: E402

model_registry.configure(Config.MODEL_CACHE_DIR, Config.TEXT_MODEL_NAME)

SAME_PAIRS = [
    ("Black leather bifold wallet lost near library", "Dark leather wallet found in main library"),
    ("Samsung Galaxy smartphone in matte black case", "Found black Android Samsung phone"),
    ("Emerald HydroFlask insulated water bottle", "Green metal water bottle left in lab"),
]
DIFF_PAIRS = [
    ("Black leather bifold wallet lost near library", "Silver Apple MacBook Pro laptop"),
    ("Samsung Galaxy smartphone in matte black case", "Red umbrella with wooden handle"),
    ("Emerald HydroFlask insulated water bottle", "Student ID card and dorm keys"),
]

same_scores = [cosine(encode_one(a), encode_one(b)) for a, b in SAME_PAIRS]
diff_scores = [cosine(encode_one(a), encode_one(b)) for a, b in DIFF_PAIRS]
print("Text raw cosine (same):", [round(s, 3) for s in same_scores], "avg=", round(sum(same_scores) / len(same_scores), 3))
print("Text raw cosine (diff):", [round(s, 3) for s in diff_scores], "avg=", round(sum(diff_scores) / len(diff_scores), 3))
print("Configured calibration:", Config.CALIBRATION)
