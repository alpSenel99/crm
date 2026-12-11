"""Medya yükleme: içerik türü dosyanın ilk baytlarından tespit edilir (uzantıya/Content-Type'a güvenilmez)."""

from __future__ import annotations

import hashlib
import io
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from PIL import Image, UnidentifiedImageError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import MediaAsset
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.errors import WhatsAppApiError

MAX_IMAGE_BYTES = 5 * 1024 * 1024
MAX_VIDEO_BYTES = 16 * 1024 * 1024
RECOMMENDED_IMAGE_SIZES = {(1080, 1080), (1080, 1350)}
EXTENSIONS = {"image/jpeg": "jpg", "image/png": "png", "video/mp4": "mp4", "video/3gpp": "3gp"}


class MediaValidationError(ValueError):
    pass


@dataclass
class MediaInfo:
    kind: str  # image | video
    mime_type: str
    width: int | None = None
    height: int | None = None
    warnings: list[str] = field(default_factory=list)


def sniff_mime(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if len(data) >= 12 and data[4:8] == b"ftyp":
        brand = data[8:12]
        return "video/3gpp" if brand.startswith((b"3gp", b"3g2")) else "video/mp4"
    return None


def inspect_media(data: bytes) -> MediaInfo:
    if not data:
        raise MediaValidationError("Dosya boş.")
    mime = sniff_mime(data)
    if mime is None:
        raise MediaValidationError("Desteklenmeyen dosya türü. Görsel için JPEG/PNG, video için MP4/3GP yükleyin.")
    size = len(data)
    if mime.startswith("image/"):
        if size > MAX_IMAGE_BYTES:
            raise MediaValidationError(f"Görsel en fazla 5 MB olabilir (yüklenen: {size / 1048576:.1f} MB).")
        try:
            with Image.open(io.BytesIO(data)) as img:
                img.verify()
            with Image.open(io.BytesIO(data)) as img:
                width, height = img.size
        except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as e:
            raise MediaValidationError("Görsel dosyası okunamadı veya bozuk.") from e
        info = MediaInfo(kind="image", mime_type=mime, width=width, height=height)
        if (width, height) not in RECOMMENDED_IMAGE_SIZES:
            info.warnings.append(
                f"Görsel boyutu {width}x{height}. WhatsApp'ta en iyi görünüm için 1080x1080 (kare) "
                "veya 1080x1350 (dikey) önerilir."
            )
        return info
    if size > MAX_VIDEO_BYTES:
        raise MediaValidationError(f"Video en fazla 16 MB olabilir (yüklenen: {size / 1048576:.1f} MB).")
    return MediaInfo(kind="video", mime_type=mime)


async def store_media(
    db: AsyncSession,
    client: WhatsAppClient,
    data: bytes,
    original_filename: str,
    *,
    created_by: uuid.UUID | None,
    for_template_example: bool = True,
    upload_to_meta: bool = True,
    source: str = "staff",
) -> tuple[MediaAsset, MediaInfo]:
    info = inspect_media(data)
    digest = hashlib.sha256(data).hexdigest()

    existing = (
        (await db.execute(select(MediaAsset).where(MediaAsset.sha256 == digest, MediaAsset.source == source)))
        .scalars()
        .first()
    )
    if existing is not None:
        info.warnings.append("Bu dosya daha önce yüklenmiş; mevcut kayıt kullanıldı.")
        return existing, info

    now = datetime.now(UTC)
    rel = Path(f"{now:%Y/%m}") / f"{uuid.uuid4().hex}.{EXTENSIONS[info.mime_type]}"
    path = Path(get_settings().media_root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)

    safe_name = Path(original_filename or "dosya").name[:200]
    asset = MediaAsset(
        original_filename=safe_name,
        mime_type=info.mime_type,
        size_bytes=len(data),
        width=info.width,
        height=info.height,
        sha256=digest,
        source=source,
        storage_path=str(rel).replace("\\", "/"),
        created_by=created_by,
    )
    if upload_to_meta:
        try:
            asset.meta_media_id = await client.upload_media(data, info.mime_type, safe_name)
            asset.meta_media_uploaded_at = now
        except WhatsAppApiError as e:
            info.warnings.append(f"Meta'ya yükleme başarısız, daha sonra tekrar denenebilir: {e}")
    if for_template_example:
        try:
            asset.meta_header_handle = await client.upload_template_example(data, info.mime_type, safe_name)
        except WhatsAppApiError as e:
            info.warnings.append(f"Şablon örnek medyası yüklenemedi: {e}")
    db.add(asset)
    await db.flush()
    return asset, info


def media_path(asset: MediaAsset) -> Path:
    root = Path(get_settings().media_root).resolve()
    path = (root / asset.storage_path).resolve()
    if root not in path.parents:
        raise MediaValidationError("Geçersiz dosya yolu.")
    return path


class MediaReferenceError(ValueError):
    pass


async def resolve_media_ref(db: AsyncSession, ref: str | None) -> dict[str, Any] | None:
    """Medya referansı: yüklenen MediaAsset id'si (UUID) veya doğrudan Meta media_id → {"id": media_id}."""
    if not ref:
        return None
    try:
        asset_id = uuid.UUID(str(ref))
    except ValueError:
        return {"id": str(ref)}
    asset = await db.get(MediaAsset, asset_id)
    if asset is None or not asset.meta_media_id:
        raise MediaReferenceError("Medya bulunamadı veya Meta'ya yüklenmemiş.")
    return {"id": asset.meta_media_id}
