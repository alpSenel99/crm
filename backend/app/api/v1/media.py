from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import select

from app.api.deps import DB, Meta, require
from app.models import MediaAsset, User
from app.rbac.roles import Perm
from app.schemas.messaging import MediaOut, MediaUploadOut
from app.services import audit
from app.services.media import MAX_VIDEO_BYTES, MediaValidationError, media_path, store_media
from app.whatsapp.client import WhatsAppClient, get_whatsapp_client

router = APIRouter(prefix="/media", tags=["Medya"])

Uploader = Annotated[User, Depends(require(Perm.CAMPAIGN_SEND))]
Reader = Annotated[User, Depends(require(Perm.TEMPLATE_READ))]


@router.post("", response_model=MediaUploadOut, status_code=201, summary="Görsel/video yükle (Meta media_id alınır)")
async def upload(
    db: DB,
    user: Uploader,
    meta: Meta,
    client: Annotated[WhatsAppClient, Depends(get_whatsapp_client)],
    file: Annotated[UploadFile, File(description="JPEG/PNG (≤5 MB) veya MP4/3GP (≤16 MB)")],
    for_template_example: Annotated[bool, Form()] = True,
):
    data = await file.read(MAX_VIDEO_BYTES + 1)
    try:
        asset, info = await store_media(
            db, client, data, file.filename or "dosya", created_by=user.id, for_template_example=for_template_example
        )
    except MediaValidationError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=str(e)) from None
    await audit.log(db, actor=user, action="media.upload", entity_type="media", entity_id=asset.id,
                    after={"filename": asset.original_filename, "mime": asset.mime_type}, meta=meta)  # fmt: skip
    await db.commit()
    return MediaUploadOut(media=MediaOut.model_validate(asset), warnings=info.warnings)


@router.get("", response_model=list[MediaOut], summary="Yüklenen medyalar")
async def list_media(db: DB, user: Reader):
    return (await db.execute(select(MediaAsset).order_by(MediaAsset.created_at.desc()).limit(200))).scalars().all()


@router.get("/{media_id}/file", summary="Medya dosyasını indir/önizle")
async def get_file(media_id: uuid.UUID, db: DB, user: Reader):
    asset = await db.get(MediaAsset, media_id)
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Medya bulunamadı.")
    path = media_path(asset)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Dosya diskte bulunamadı.")
    return FileResponse(path, media_type=asset.mime_type, filename=asset.original_filename)
