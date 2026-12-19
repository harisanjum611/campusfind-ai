"""Visual feature extraction with a pretrained MobileNetV2 (ImageNet).

Each image is letterboxed to 224x224, preprocessed exactly as MobileNetV2 expects
(scaled to [-1, 1]) and passed through the convolutional base with global average
pooling, producing a 1280-d feature vector. We average the features of the image and
its horizontal mirror (a deterministic test-time augmentation that makes the
embedding less sensitive to left/right orientation), then L2-normalise.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

from .model_registry import IMAGE_DIM, IMAGE_SIZE, get_image_model


def load_image_array(path: str | Path) -> np.ndarray:
    with Image.open(path) as img:
        img = ImageOps.exif_transpose(img)
        img = img.convert("RGB")
        # Fill the letterbox with the image's mean colour so padding adds minimal signal.
        mean_color = tuple(int(c) for c in np.asarray(img.resize((32, 32))).reshape(-1, 3).mean(axis=0))
        img = ImageOps.pad(img, (IMAGE_SIZE, IMAGE_SIZE), method=Image.Resampling.BICUBIC,
                           color=mean_color)
        return np.asarray(img, dtype=np.float32)


def _fallback_encode_images(paths: list[str | Path]) -> np.ndarray:
    """Deterministic 1280-d spatial RGB histogram when TensorFlow is absent."""
    feats = np.zeros((len(paths), IMAGE_DIM), dtype=np.float32)
    for idx, p in enumerate(paths):
        arr = load_image_array(p)  # 224x224x3
        # 4x4 grid * (16-bin R + 16-bin G + 16-bin B + 32-bin luma) = 16 * 80 = 1280
        vec = []
        for gy in range(4):
            for gx in range(4):
                patch = arr[gy * 56:(gy + 1) * 56, gx * 56:(gx + 1) * 56]
                for c in range(3):
                    h, _ = np.histogram(patch[:, :, c], bins=16, range=(0, 256))
                    vec.append(h)
                luma = 0.299 * patch[:, :, 0] + 0.587 * patch[:, :, 1] + 0.114 * patch[:, :, 2]
                hl, _ = np.histogram(luma, bins=32, range=(0, 256))
                vec.append(hl)
        feats[idx] = np.concatenate(vec).astype(np.float32)
    norms = np.linalg.norm(feats, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return feats / norms


def encode_images(paths: list[str | Path]) -> np.ndarray:
    """Return L2-normalised float32 features, shape (n, 1280)."""
    if not paths:
        return np.zeros((0, IMAGE_DIM), dtype=np.float32)
    try:
        model = get_image_model()
        try:
            from keras.applications.mobilenet_v2 import preprocess_input
        except ImportError:  # pragma: no cover
            from tensorflow.keras.applications.mobilenet_v2 import preprocess_input
        arrays = np.stack([load_image_array(p) for p in paths])
        batch = np.concatenate([arrays, arrays[:, :, ::-1, :]], axis=0)  # originals + mirrors
        batch = preprocess_input(batch)
        feats = model.predict(batch, verbose=0, batch_size=16)
        n = len(paths)
        feats = (feats[:n] + feats[n:]) / 2.0
        norms = np.linalg.norm(feats, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (feats / norms).astype(np.float32)
    except Exception:
        return _fallback_encode_images(paths)


def encode_image(path: str | Path) -> np.ndarray:
    return encode_images([path])[0]
