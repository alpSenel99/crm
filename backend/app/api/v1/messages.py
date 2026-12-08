from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import DB, Meta, require
from app.models import MediaAsset, Template, User
from app.rbac.roles import Perm
from app.schemas.messaging import CardInput, MessageOut, SendTemplateRequest, SendTextRequest
from app.services import audit, messaging
from app.services.members import get_scoped_member
from app.services.template_vars import VariableResolutionError
from app.whatsapp.client import WhatsAppClient, get_whatsapp_client
from app.whatsapp.errors import (
    ConsentRequiredError,
    PayloadValidationError,
    ServiceWindowClosedError,
    WhatsAppError,
)

router = APIRouter(prefix="/messages", tags=["Mesaj Gönderimi"])

Client = Annotated[WhatsAppClient, Depends(get_whatsapp_client)]


def http_error(e: Exception) -> HTTPException:
    if isinstance(e, ConsentRequiredError):
        return HTTPException(status.HTTP_409_CONFLICT, detail={"code": "NO_CONSENT", "message": str(e)})
    if isinstance(e, ServiceWindowClosedError):
        return HTTPException(status.HTTP_409_CONFLICT, detail={"code": "WINDOW_CLOSED", "message": str(e)})
    if isinstance(e, (PayloadValidationError, VariableResolutionError)):
        return HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, detail={"code": "INVALID_PAYLOAD", "errors": e.errors}
        )
    return HTTPException(status.HTTP_400_BAD_REQUEST, detail={"code": "WHATSAPP_ERROR", "message": str(e)})


async def resolve_media(db: AsyncSession, ref: str | None) -> dict[str, Any] | None:
    """Medya referansı: yüklenen MediaAsset id'si (UUID) veya doğrudan Meta media_id."""
    if not ref:
        return None
    try:
        asset_id = uuid.UUID(ref)
    except ValueError:
        return {"id": ref}
    asset = await db.get(MediaAsset, asset_id)
    if asset is None or not asset.meta_media_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Medya bulunamadı veya Meta'ya yüklenmemiş.")
    return {"id": asset.meta_media_id}


async def resolve_cards(db: AsyncSession, cards: list[CardInput]) -> list[dict[str, Any]]:
    return [
        {"media": await resolve_media(db, c.media_id), "values": c.values, "button_params": c.button_params}
        for c in cards
    ]


@router.post("/text", response_model=MessageOut, summary="Serbest metin yanıtı (24 saat penceresi içinde)")
async def send_text(
    body: SendTextRequest, db: DB, client: Client, user: Annotated[User, Depends(require(Perm.INBOX_REPLY))]
):
    member = await get_scoped_member(db, user, body.member_id)
    try:
        msg = await messaging.send_text(db, client, member, body.text, sent_by_user_id=user.id)
    except WhatsAppError as e:
        raise http_error(e) from None
    await db.commit()
    return msg


@router.post("/template", response_model=MessageOut, summary="Tek üyeye onaylı şablon gönder (test/manuel)")
async def send_template(
    body: SendTemplateRequest,
    db: DB,
    client: Client,
    meta: Meta,
    user: Annotated[User, Depends(require(Perm.CAMPAIGN_SEND))],
):
    member = await get_scoped_member(db, user, body.member_id)
    template = (await db.execute(select(Template).where(Template.id == body.template_id))).scalar_one_or_none()
    if template is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Şablon bulunamadı.")
    try:
        msg = await messaging.send_template(
            db,
            client,
            member,
            template,
            values=body.values,
            header_media=await resolve_media(db, body.header_media_id),
            button_params=body.button_params,
            cards=await resolve_cards(db, body.cards),
            sent_by_user_id=user.id,
        )
    except (WhatsAppError, VariableResolutionError) as e:
        raise http_error(e) from None
    await audit.log(
        db,
        actor=user,
        action="message.send_template",
        entity_type="member",
        entity_id=member.id,
        province_id=member.province_id,
        district_id=member.district_id,
        after={"template": template.name, "status": msg.status.value, "wamid": msg.wamid},
        meta=meta,
    )
    await db.commit()
    return msg
