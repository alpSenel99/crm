"""Sistem durumu: Meta WhatsApp ve yapay zekâ bağlantılarının adım adım kontrolü (yalnızca merkez yöneticisi)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.ai import AiError, MockAiProvider, ensure_budget, get_ai_provider, month_spend, record_usage
from app.api.deps import DB, Meta, require
from app.core.config import get_settings
from app.models import User, WebhookEvent
from app.rbac.roles import Perm
from app.schemas.system import AiStatusOut, AiTestOut, HealthOut, WhatsAppStatusOut
from app.services import audit, health
from app.whatsapp import diagnostics as diag

router = APIRouter(prefix="/system", tags=["Sistem"])
SystemReader = Annotated[User, Depends(require(Perm.SYSTEM_READ))]


async def diagnostics_http() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(timeout=8.0) as http:
        yield http


@router.get("/whatsapp-status", response_model=WhatsAppStatusOut, summary="Meta WhatsApp bağlantı durumu")
async def whatsapp_status(
    db: DB, user: SystemReader, http: Annotated[httpx.AsyncClient, Depends(diagnostics_http)]
) -> WhatsAppStatusOut:
    s = get_settings()
    now = datetime.now(UTC)
    graph = await diag.check_graph(s, http) if not s.whatsapp_mock_mode else {"phone": None, "account": None}
    tunnel = await diag.check_tunnel(s, http)
    last, recent = (
        await db.execute(
            select(
                func.max(WebhookEvent.received_at),
                func.count().filter(WebhookEvent.received_at >= now - timedelta(hours=24)),
            )
        )
    ).one()
    return WhatsAppStatusOut.model_validate(
        {
            "mode": "mock" if s.whatsapp_mock_mode else "live",
            "api_version": s.whatsapp_api_version,
            "config": diag.config_report(s),
            **graph,
            "tunnel": tunnel,
            "webhook_path": diag.WEBHOOK_PATH,
            "webhook": {"last_received_at": last, "received_24h": recent or 0},
            "checked_at": now,
        }
    )


@router.get("/health", response_model=HealthOut, summary="Sistem sağlığı (kuyruk, Meta hataları, yedek)")
async def system_health(
    db: DB, user: SystemReader, http: Annotated[httpx.AsyncClient, Depends(diagnostics_http)]
) -> HealthOut:
    import redis.asyncio as aioredis

    s = get_settings()
    redis = aioredis.from_url(s.redis_url, socket_connect_timeout=2)
    try:
        checks = await health.run_checks(db, redis, s, http)
    finally:
        await redis.aclose()
    return HealthOut.model_validate(
        {"checks": health.as_dicts(checks), "monitoring": bool(s.sentry_dsn), "checked_at": datetime.now(UTC)}
    )


AI_TEST_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}


@router.get("/ai-status", response_model=AiStatusOut, summary="Yapay zekâ (Claude) bağlantı durumu")
async def ai_status(db: DB, user: SystemReader) -> AiStatusOut:
    s = get_settings()
    return AiStatusOut(
        provider=s.ai_provider,
        active="mock" if isinstance(get_ai_provider(), MockAiProvider) else "anthropic",
        key_set=bool(s.anthropic_api_key),
        model=s.ai_model,
        month_spend_usd=round(await month_spend(db), 4),
        monthly_budget_usd=s.ai_monthly_budget_usd,
        auto_reply=s.assistant_auto_reply,
        real_line=not s.whatsapp_mock_mode,
        checked_at=datetime.now(UTC),
    )


@router.post("/ai-test", response_model=AiTestOut, summary="Yapay zekâya küçük bir deneme isteği gönder")
async def ai_test(db: DB, user: SystemReader, meta: Meta) -> AiTestOut:
    """Claude'a çok kısa bir istek gönderir; maliyeti aylık harcamaya yazılır. Sahte sağlayıcıda istek atılmaz."""
    ai = get_ai_provider()
    if isinstance(ai, MockAiProvider):
        return AiTestOut(ok=False, message="Şu an sahte yapay zekâ çalışıyor; gerçek bir bağlantı denenmedi.")
    try:
        await ensure_budget(db)
        result = await ai.complete_json(
            system="Bu bir bağlantı denemesidir. Yalnızca istenen JSON nesnesini döndür.",
            user='{"ok": true} döndür.',
            schema=AI_TEST_SCHEMA,
        )
    except AiError as e:
        return AiTestOut(ok=False, message=str(e))
    await record_usage(db, result)
    await audit.log(db, actor=user, action="system.ai_test", entity_type="system", meta=meta)
    await db.commit()
    return AiTestOut(ok=True, message="Claude cevap verdi; bağlantı çalışıyor.")
