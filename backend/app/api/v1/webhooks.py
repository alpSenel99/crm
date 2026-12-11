"""Meta WhatsApp webhook alıcısı.

GET  → abonelik doğrulaması (hub.mode / hub.verify_token / hub.challenge)
POST → X-Hub-Signature-256 doğrulaması, idempotent kayıt ve işleme
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy.dialects.postgresql import insert

from app.api.deps import DB
from app.core.config import get_settings
from app.models import WebhookEvent
from app.services.webhook import process_payload
from app.whatsapp.signature import verify_signature
from app.workers.tasks import enqueue_assistant, fetch_inbound_media

router = APIRouter(prefix="/webhooks", tags=["WhatsApp Webhook"])
log = logging.getLogger("app.webhook")

MAX_BODY_BYTES = 2 * 1024 * 1024


@router.get("/whatsapp", response_class=PlainTextResponse, summary="Meta webhook abonelik doğrulaması")
async def verify(request: Request) -> str:
    q = request.query_params
    expected = get_settings().webhook_verify_token
    token = q.get("hub.verify_token") or ""
    if q.get("hub.mode") == "subscribe" and expected and hmac.compare_digest(token, expected):
        return q.get("hub.challenge", "")
    raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Doğrulama başarısız.")


@router.post("/whatsapp", summary="Meta webhook olayları (imza doğrulamalı)")
async def receive(request: Request, db: DB) -> dict:
    raw = await request.body()
    if len(raw) > MAX_BODY_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, detail="İstek gövdesi çok büyük.")

    secret = get_settings().webhook_app_secret
    if secret is None:
        log.error("Webhook alındı ama WHATSAPP_APP_SECRET tanımlı değil; reddedildi.")
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, detail="Webhook yapılandırılmamış.")
    if not verify_signature(raw, request.headers.get("x-hub-signature-256"), secret):
        log.warning("Geçersiz webhook imzası (ip=%s)", request.client.host if request.client else "-")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Geçersiz imza.")

    try:
        payload = json.loads(raw)
    except ValueError:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Geçersiz JSON.") from None
    if not isinstance(payload, dict):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Geçersiz gövde.")

    # Idempotency: Meta aynı gövdeyi tekrar gönderirse (retry) ikinci kez işlenmez
    event_key = hashlib.sha256(raw).hexdigest()
    inserted = await db.execute(
        insert(WebhookEvent)
        .values(signature_valid=True, event_key=event_key, payload=payload)
        .on_conflict_do_nothing(index_elements=[WebhookEvent.event_key])
        .returning(WebhookEvent.id)
    )
    event_id = inserted.scalar_one_or_none()
    if event_id is None:
        await db.rollback()
        return {"status": "duplicate"}

    try:
        summary = await process_payload(db, payload)
    except Exception:
        # Kayıt geri alınır ve 500 döner → Meta tekrar dener; tekrar denemede yeniden işlenir
        await db.rollback()
        log.exception("Webhook işlenemedi")
        raise
    event = await db.get(WebhookEvent, event_id)
    if event is not None:
        event.processed_at = datetime.now(UTC)
    await db.commit()
    # Görev commit'ten SONRA kuyruğa alınır; yoksa mesaj henüz görünmez. Kuyruk hatası webhook'u bozmamalı.
    for message_id in summary.media_message_ids:
        try:
            fetch_inbound_media.delay(str(message_id))
        except Exception:
            log.exception("Gelen medya görevi kuyruğa alınamadı: %s", message_id)
    # Karar ağacının işlemediği metin/foto/video mesajları yapay zekâ asistanına (gecikmeli, konuşma başına tek iş)
    for conversation_id in summary.assistant_conversation_ids:
        try:
            await enqueue_assistant(conversation_id)
        except Exception:
            log.exception("Asistan görevi kuyruğa alınamadı: %s", conversation_id)
    return {
        "status": "ok",
        "messages": summary.messages,
        "statuses": summary.statuses,
        "duplicates": summary.duplicates,
        "unknown_statuses": summary.unknown_statuses,
    }
