from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from fastapi.responses import FileResponse
from sqlalchemy import or_, select

from app.api.deps import DB, CurrentUser, Meta, require
from app.models import Complaint, Conversation, MediaAsset, Message, User
from app.rbac.roles import Perm
from app.rbac.scoping import scope_query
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
    return (
        (
            await db.execute(
                select(MediaAsset).where(MediaAsset.source == "staff").order_by(MediaAsset.created_at.desc()).limit(200)
            )
        )
        .scalars()
        .all()
    )


@router.get("/{media_id}/file", summary="Medya dosyasını indir/önizle")
async def get_file(media_id: uuid.UUID, db: DB, user: CurrentUser):
    asset = await db.get(MediaAsset, media_id)
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Medya bulunamadı.")
    if asset.source == "inbound":
        # Vatandaş dosyası: yalnızca ilgili konuşmayı görebilen gelen kutusu kullanıcıları açabilir
        visible = None
        try:
            await require(Perm.INBOX_READ)(user)
        except HTTPException:
            pass
        else:
            visible = (
                await db.execute(
                    scope_query(
                        select(Message.id).join(Conversation, Conversation.id == Message.conversation_id),
                        Conversation,
                        user,
                    )
                    .where(Message.content["asset_id"].astext == str(asset.id))
                    .limit(1)
                )
            ).first()
        complaint_reader = False
        if visible is None:
            try:  # require(): merkez yöneticisi için iki adımlı doğrulama kuralı da uygulanır
                await require(Perm.COMPLAINT_READ)(user)
                complaint_reader = True
            except HTTPException:
                pass
        if complaint_reader:
            # Şikâyet ataması, o şikâyetin kanıtlarını ve konuşmasındaki dosyaları okuma izni verir
            in_assigned_conv = (
                select(Message.id)
                .where(
                    Message.conversation_id == Complaint.conversation_id,
                    Message.content["asset_id"].astext == str(asset.id),
                )
                .exists()
            )
            visible = (
                await db.execute(
                    select(Complaint.id)
                    .where(
                        Complaint.assigned_user_id == user.id,
                        or_(Complaint.evidence_asset_ids.contains([asset.id]), in_assigned_conv),
                    )
                    .limit(1)
                )
            ).first()
        if visible is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Medya bulunamadı.")
    else:
        await require(Perm.TEMPLATE_READ)(user)
    path = media_path(asset)
    if not path.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Dosya diskte bulunamadı.")
    return FileResponse(path, media_type=asset.mime_type, filename=asset.original_filename)
