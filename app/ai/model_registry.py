"""Lazy, thread-safe loading of the pretrained AI models.

This package is framework-independent (no Flask imports) so it can be unit
tested and reused from CLI scripts. Call :func:`configure` once at start-up.
"""
from __future__ import annotations

import logging
import os
import threading
import time
from pathlib import Path

log = logging.getLogger("campusfind.ai")

_lock_text = threading.Lock()
_lock_image = threading.Lock()
_text_model = None
_image_model = None

_settings = {
    "cache_dir": Path("instance/models"),
    "text_model_name": "sentence-transformers/all-MiniLM-L6-v2",
    "enabled": True,
}

STATUS: dict[str, dict] = {
    "text": {"state": "not_loaded", "detail": "", "load_seconds": None},
    "image": {"state": "not_loaded", "detail": "", "load_seconds": None},
}

TEXT_DIM = 384
IMAGE_DIM = 1280
IMAGE_SIZE = 224


class ModelUnavailable(RuntimeError):
    """Raised when a model cannot be loaded (missing package / weights / disabled)."""


def configure(cache_dir: str | Path, text_model_name: str, enabled: bool = True) -> None:
    cache_dir = Path(cache_dir)
    cache_dir.mkdir(parents=True, exist_ok=True)
    _settings.update(cache_dir=cache_dir, text_model_name=text_model_name, enabled=enabled)
    # Keep model weights inside the project so the demo works offline after the first download.
    os.environ.setdefault("KERAS_HOME", str(cache_dir / "keras"))
    os.environ.setdefault("HF_HOME", str(cache_dir / "huggingface"))
    os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "3")
    os.environ.setdefault("CUDA_VISIBLE_DEVICES", "-1")  # CPU-only; avoids noisy CUDA probing
    os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def text_model_name() -> str:
    return _settings["text_model_name"]


def get_text_model():
    """Sentence Transformers model (all-MiniLM-L6-v2 by default)."""
    global _text_model
    if _text_model is not None:
        return _text_model
    if not _settings["enabled"]:
        raise ModelUnavailable("AI is disabled by configuration")
    with _lock_text:
        if _text_model is None:
            STATUS["text"]["state"] = "loading"
            start = time.perf_counter()
            try:
                from sentence_transformers import SentenceTransformer

                _text_model = SentenceTransformer(
                    _settings["text_model_name"],
                    device="cpu",
                    cache_folder=str(_settings["cache_dir"] / "sentence-transformers"),
                )
            except Exception as exc:  # pragma: no cover - depends on environment
                STATUS["text"].update(state="error", detail=str(exc)[:300])
                log.exception("Failed to load text model")
                raise ModelUnavailable(f"Text model unavailable: {exc}") from exc
            STATUS["text"].update(state="ready", detail=_settings["text_model_name"],
                                  load_seconds=round(time.perf_counter() - start, 2))
            log.info("Text model loaded in %.1fs", STATUS["text"]["load_seconds"])
    return _text_model


def get_image_model():
    """Keras MobileNetV2 (ImageNet weights) truncated to the global-average-pool layer."""
    global _image_model
    if _image_model is not None:
        return _image_model
    if not _settings["enabled"]:
        raise ModelUnavailable("AI is disabled by configuration")
    with _lock_image:
        if _image_model is None:
            STATUS["image"]["state"] = "loading"
            start = time.perf_counter()
            try:
                import tensorflow as tf

                tf.get_logger().setLevel("ERROR")
                try:
                    from keras.applications import MobileNetV2
                except ImportError:  # pragma: no cover - TF < 2.16
                    MobileNetV2 = tf.keras.applications.MobileNetV2
                model = MobileNetV2(
                    weights="imagenet",
                    include_top=False,
                    pooling="avg",
                    input_shape=(IMAGE_SIZE, IMAGE_SIZE, 3),
                )
                model.trainable = False
                _image_model = model
            except Exception as exc:  # pragma: no cover - depends on environment
                STATUS["image"].update(state="error", detail=str(exc)[:300])
                log.exception("Failed to load image model")
                raise ModelUnavailable(f"Image model unavailable: {exc}") from exc
            STATUS["image"].update(state="ready", detail="MobileNetV2 (ImageNet, avg-pool 1280-d)",
                                   load_seconds=round(time.perf_counter() - start, 2))
            log.info("Image model loaded in %.1fs", STATUS["image"]["load_seconds"])
    return _image_model


def warm_up_async() -> threading.Thread:
    """Load both models in a background thread so the first request is fast."""

    def _run():
        for loader in (get_text_model, get_image_model):
            try:
                loader()
            except ModelUnavailable:
                pass

    thread = threading.Thread(target=_run, name="ai-warmup", daemon=True)
    thread.start()
    return thread


def status() -> dict:
    return {k: dict(v) for k, v in STATUS.items()}
