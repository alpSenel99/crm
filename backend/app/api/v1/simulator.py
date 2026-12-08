"""WhatsApp simülatörü (yalnızca WHATSAPP_MOCK_MODE=true).

"Üye yanıtı simüle et" araçları, Meta formatında webhook gövdesi üretip HMAC ile imzalar ve
uygulamanın GERÇEK `/api/v1/webhooks/whatsapp` uç noktasına gönderir (imza doğrulama, idempotency
ve durum işleme dahil tüm yol uçtan uca çalışır).
"""

from __future__ import annotations

import json
import uuid
from typing import Annotated, Any

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select

from app.api.deps import DB, require
from app.core.config import get_settings
from app.models import Member, Message, User
from app.rbac.roles import Perm
from app.schemas.messaging import (
    MessageOut,
    SimConversationOut,
    SimInboundRequest,
    SimResult,
    SimStatusRequest,
)
from app.services.members import get_scoped_member
from app.services.messaging import service_window_open, service_window_remaining
from app.utils.phone import normalize_phone
from app.whatsapp import webhook_payloads as wp
from app.whatsapp.signature import sign


def _mock_only() -> None:
    if not get_settings().whatsapp_mock_mode:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Simülatör yalnızca mock modda kullanılabilir.")


router = APIRouter(prefix="/simulator", tags=["WhatsApp Simülatörü"], dependencies=[Depends(_mock_only)])

Operator = Annotated[User, Depends(require(Perm.INBOX_ASSIGN))]
Viewer = Annotated[User, Depends(require(Perm.INBOX_READ))]


async def post_to_webhook(request: Request, payload: dict[str, Any]) -> dict[str, Any]:
    """Payload'ı imzalayıp aynı uygulamanın webhook uç noktasına ASGI üzerinden gönderir."""
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    secret = get_settings().webhook_app_secret or ""
    headers = {"Content-Type": "application/json", "X-Hub-Signature-256": sign(body, secret)}
    transport = httpx.ASGITransport(app=request.app)
    async with httpx.AsyncClient(transport=transport, base_url="http://simulator.internal") as c:
        resp = await c.post("/api/v1/webhooks/whatsapp", content=body, headers=headers)
    return {"status_code": resp.status_code, "body": resp.json()}


@router.post("/inbound", response_model=SimResult, summary="Üye yanıtını simüle et (metin / buton / liste)")
async def simulate_inbound(body: SimInboundRequest, request: Request, db: DB, user: Operator):
    if body.member_id:
        member = await get_scoped_member(db, user, body.member_id)
        if not member.phone:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Üyenin telefon numarası yok.")
        phone = member.phone
    elif body.phone:
        phone = normalize_phone(body.phone)
        if phone is None:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Geçersiz telefon numarası.")
    else:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="member_id veya phone verilmelidir.")

    if body.kind == "text" and not body.text:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Metin mesajı için 'text' gerekli.")
    if body.kind != "text" and not (body.reply_id or body.reply_title):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Buton/liste yanıtı için reply_id veya reply_title gerekli."
        )

    payload = wp.inbound_message(
        phone,
        kind=body.kind,
        text=body.text,
        reply_id=body.reply_id or body.reply_title,
        reply_title=body.reply_title or body.reply_id,
        context_wamid=body.context_wamid,
        profile_name=body.profile_name,
    )
    # Webhook ayrı bir oturumda çalışır; bu oturumun açık işlemini kapat
    await db.rollback()
    return SimResult(webhook_responses=[await post_to_webhook(request, payload)], payloads=[payload])


@router.post("/status", response_model=SimResult, summary="Giden mesaj için teslim durumu simüle et")
async def simulate_status(body: SimStatusRequest, request: Request, db: DB, user: Operator):
    msg = (await db.execute(select(Message).where(Message.wamid == body.wamid))).scalar_one_or_none()
    if msg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Bu wamid ile mesaj bulunamadı.")
    member = await get_scoped_member(db, user, msg.member_id, include_deleted=True)
    recipient = member.phone or "0"
    base_ts = int(msg.created_at.timestamp())
    await db.rollback()  # okuma oturumu kapanır; webhook kendi oturumunda yazar

    if body.lifecycle:
        steps = ["sent", "delivered", "read"] if body.status != "failed" else ["sent", "failed"]
    else:
        steps = [body.status]
    payloads, responses = [], []
    for i, st in enumerate(steps):
        # Her adım farklı zaman damgası taşır → gövdeler farklı olur, idempotency anahtarı çakışmaz
        p = wp.status_update(body.wamid, st, recipient, timestamp=base_ts + i + 1)
        payloads.append(p)
        responses.append(await post_to_webhook(request, p))
    return SimResult(webhook_responses=responses, payloads=payloads)


@router.get(
    "/conversations/{member_id}",
    response_model=SimConversationOut,
    summary="Telefon önizlemesi için üyenin tüm mesajları",
)
async def simulator_conversation(member_id: uuid.UUID, db: DB, user: Viewer):
    member: Member = await get_scoped_member(db, user, member_id)
    rows = (
        (await db.execute(select(Message).where(Message.member_id == member.id).order_by(Message.created_at)))
        .scalars()
        .all()
    )
    return SimConversationOut(
        member_id=member.id,
        full_name=member.full_name,
        phone=member.phone,
        opt_in_status=member.opt_in_status,
        service_window_open=service_window_open(member),
        service_window_remaining_sec=service_window_remaining(member),
        messages=[MessageOut.model_validate(m) for m in rows],
    )
