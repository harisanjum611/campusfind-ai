"""Pre-download the pretrained models into instance/models so the app works offline.

Usage:  python scripts/download_models.py
"""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from config import Config  # noqa: E402
from app.ai import model_registry  # noqa: E402

model_registry.configure(Config.MODEL_CACHE_DIR, Config.TEXT_MODEL_NAME)

for name, loader in (("Sentence Transformer", model_registry.get_text_model),
                     ("MobileNetV2", model_registry.get_image_model)):
    t = time.perf_counter()
    print(f"Loading {name} ...", flush=True)
    loader()
    print(f"  ready in {time.perf_counter() - t:.1f}s", flush=True)

print("Models cached in", Config.MODEL_CACHE_DIR)
