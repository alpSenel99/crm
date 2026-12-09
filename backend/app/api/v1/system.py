"""Sistem durumu: Meta WhatsApp bağlantısının adım adım kontrolü (yalnızca merkez yöneticisi)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from typing import Annotated

import httpx
from fastapi import APIRouter, Depends
from sqlalchemy import func, select

from app.api.deps import DB, require
from app.core.config import get_settings
from app.models import User, WebhookEvent
from app.rbac.roles import Perm
from app.schemas.system import WhatsAppStatusOut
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
