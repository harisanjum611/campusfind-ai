"""Secure image upload handling.

Defence in depth:
1. Extension allow-list (jpg, jpeg, png, webp).
2. Size limit (Flask MAX_CONTENT_LENGTH → 413) + explicit check.
3. Content verification with Pillow (``verify()`` then a full decode) — the real
   format must be JPEG/PNG/WEBP regardless of the filename.
4. Decompression-bomb protection (Pillow MAX_IMAGE_PIXELS).
5. Re-encoding to a fresh file: strips EXIF/GPS metadata and any trailing payload.
6. Random UUID filenames, stored outside ``/static`` and served through an
   authenticated route.
"""
from __future__ import annotations

import uuid
from pathlib import Path

from flask import current_app
from PIL import Image, ImageOps, UnidentifiedImageError
from werkzeug.datastructures import FileStorage

Image.MAX_IMAGE_PIXELS = 40_000_000  # ~40 MP


class UploadError(ValueError):
    pass


def _upload_root() -> Path:
    return Path(current_app.config["UPLOAD_DIR"])


def save_image(file: FileStorage | None, subdir: str = "items", max_dim: int | None = None) -> str | None:
    """Validate and store an uploaded image. Returns relative path like 'items/<uuid>.jpg'."""
    if file is None or not file.filename:
        return None
    if subdir not in ("items", "avatars"):
        raise UploadError("Invalid upload target.")
    ext = file.filename.rsplit(".", 1)[-1].lower() if "." in file.filename else ""
    if ext not in current_app.config["ALLOWED_IMAGE_EXTENSIONS"]:
        raise UploadError("Only JPG, PNG or WEBP images are allowed.")

    file.stream.seek(0, 2)
    size = file.stream.tell()
    file.stream.seek(0)
    if size == 0:
        raise UploadError("The uploaded file is empty.")
    if size > current_app.config["MAX_CONTENT_LENGTH"]:
        raise UploadError("Image is too large (max 5 MB).")

    try:
        with Image.open(file.stream) as probe:
            fmt = probe.format
            probe.verify()
        if fmt not in current_app.config["ALLOWED_IMAGE_FORMATS"]:
            raise UploadError("File content is not a supported image format.")
        file.stream.seek(0)
        with Image.open(file.stream) as img:
            img = ImageOps.exif_transpose(img)
            img = img.convert("RGB")
            limit = max_dim or current_app.config["MAX_IMAGE_DIMENSION"]
            img.thumbnail((limit, limit), Image.Resampling.LANCZOS)
            dest_dir = _upload_root() / subdir
            dest_dir.mkdir(parents=True, exist_ok=True)
            name = f"{uuid.uuid4().hex}.jpg"
            img.save(dest_dir / name, format="JPEG", quality=88, optimize=True)  # no EXIF written
    except UploadError:
        raise
    except (UnidentifiedImageError, OSError, SyntaxError, Image.DecompressionBombError) as exc:
        raise UploadError("The file is not a valid image.") from exc
    return f"{subdir}/{name}"


def absolute_path(relative: str | None) -> Path | None:
    """Resolve a stored relative path safely (prevents path traversal)."""
    if not relative:
        return None
    root = _upload_root().resolve()
    candidate = (root / relative).resolve()
    if root not in candidate.parents:
        return None
    return candidate if candidate.is_file() else None


def delete_image(relative: str | None) -> None:
    path = absolute_path(relative)
    if path:
        try:
            path.unlink()
        except OSError:
            pass
