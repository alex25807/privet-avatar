"""Validate, normalize, and store user photos for photo-to-video orders."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

from PIL import Image, UnidentifiedImageError

from app.services.video_storage import storage_dir

ALLOWED_CONTENT_TYPES = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}

MAX_UPLOAD_BYTES = 8 * 1024 * 1024  # 8 MiB
MAX_EDGE_PX = 1280
JPEG_QUALITY = 90

_MAGIC_JPEG = (b"\xff\xd8\xff",)
_MAGIC_PNG = b"\x89PNG\r\n\x1a\n"
_MAGIC_WEBP = (b"RIFF", b"WEBP")


class PhotoUploadError(ValueError):
    """User-facing validation error for an uploaded photo."""


def uploads_dir() -> Path:
    path = storage_dir() / "uploads"
    path.mkdir(parents=True, exist_ok=True)
    return path


def sniff_image_format(data: bytes) -> str | None:
    if len(data) < 12:
        return None
    if data[:3] == b"\xff\xd8\xff":
        return "JPEG"
    if data.startswith(_MAGIC_PNG):
        return "PNG"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "WEBP"
    return None


def _content_type_format(content_type: str | None) -> str | None:
    if not content_type:
        return None
    return ALLOWED_CONTENT_TYPES.get(content_type.split(";")[0].strip().lower())


def validate_photo_bytes(data: bytes, content_type: str | None = None) -> str:
    if not data:
        raise PhotoUploadError("Пустой файл. Пришлите фотографию JPEG, PNG или WebP.")
    if len(data) > MAX_UPLOAD_BYTES:
        raise PhotoUploadError("Фото слишком большое. Максимум 8 МБ.")
    sniffed = sniff_image_format(data)
    declared = _content_type_format(content_type)
    if sniffed is None:
        raise PhotoUploadError("Нужна фотография в формате JPEG, PNG или WebP.")
    if declared and declared != sniffed:
        raise PhotoUploadError("Тип файла не совпадает с содержимым. Пришлите JPEG, PNG или WebP.")
    return sniffed


def normalize_photo_jpeg(data: bytes, content_type: str | None = None) -> bytes:
    validate_photo_bytes(data, content_type)
    try:
        image = Image.open(io.BytesIO(data))
        image.load()
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise PhotoUploadError("Не удалось прочитать фотографию. Пришлите JPEG, PNG или WebP.") from exc

    if image.mode not in ("RGB", "L"):
        image = image.convert("RGB")
    elif image.mode == "L":
        image = image.convert("RGB")

    width, height = image.size
    longest = max(width, height)
    if longest > MAX_EDGE_PX:
        scale = MAX_EDGE_PX / float(longest)
        image = image.resize(
            (max(1, int(width * scale)), max(1, int(height * scale))),
            Image.Resampling.LANCZOS,
        )

    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY, optimize=True)
    jpeg = buffer.getvalue()
    if not jpeg:
        raise PhotoUploadError("Не удалось обработать фотографию.")
    return jpeg


def save_order_photo(order_id: int, data: bytes, content_type: str | None = None) -> Path:
    jpeg = normalize_photo_jpeg(data, content_type)
    dest = uploads_dir() / f"{int(order_id)}_{uuid.uuid4().hex}.jpg"
    dest.write_bytes(jpeg)
    return dest


def read_photo_jpeg(path: str | Path) -> bytes:
    file_path = Path(path)
    if not file_path.is_file():
        raise PhotoUploadError("Фотография заказа не найдена.")
    data = file_path.read_bytes()
    if not data:
        raise PhotoUploadError("Фотография заказа пуста.")
    return data
