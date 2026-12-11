"""Celery görevleri: kampanya gönderimi, zamanlanmış kampanyalar, akış süresi dolumu.

Celery görevleri senkrondur; her görev kendi event loop'unu (`asyncio.run`), kendi veritabanı motorunu
(NullPool) ve kendi HTTP istemcisini açar/kapatır. Böylece süreçler/loop'lar arası bağlantı paylaşımı olmaz.
"""

from __future__ import annotations

import asyncio
import logging
import math
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx
import redis.asyncio as aioredis
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import get_settings
from app.workers.celery_app import celery_app

log = logging.getLogger("app.workers")

RUN_WINDOW_SEC = 120  # bir görev çağrısının yaklaşık en uzun süresi; sonra kendini yeniden kuyruğa alır
LOCK_TTL_SEC = RUN_WINDOW_SEC * 3


def _run_async[T](fn: Callable[[async_sessionmaker[AsyncSession]], Awaitable[T]]) -> T:
    async def main() -> T:
        engine = create_async_engine(get_settings().database_url, poolclass=NullPool)
        try:
            return await fn(async_sessionmaker(engine, expire_on_commit=False))
        finally:
            await engine.dispose()

    return asyncio.run(main())


def _make_client():
    from app.whatsapp.client import CloudApiClient, MockClient

    s = get_settings()
    if s.whatsapp_mock_mode:
        return MockClient(s), None
    http = httpx.AsyncClient(timeout=s.whatsapp_http_timeout_sec)
    return CloudApiClient(s, http=http), http


@celery_app.task(name="campaigns.run", bind=True, acks_late=True, ignore_result=True)
def run_campaign_task(self, campaign_id: str) -> dict[str, Any]:
    from app.models import Campaign
    from app.services.campaigns import run_campaign
    from app.services.rate_limit import RedisRateLimiter

    s = get_settings()

    async def go(maker: async_sessionmaker[AsyncSession]) -> dict[str, Any]:
        redis = aioredis.from_url(s.redis_url)
        lock = redis.lock(f"campaign:run:{campaign_id}", timeout=LOCK_TTL_SEC, blocking=False)
        if not await lock.acquire():
            await redis.aclose()
            return {"status": "already_running"}
        client, http = _make_client()
        try:
            async with maker() as db:
                c = await db.get(Campaign, uuid.UUID(campaign_id))
                rate = c.rate_limit_per_sec if c else 1
            max_batches = max(1, math.ceil(rate * RUN_WINDOW_SEC / s.campaign_batch_size))
            res = await run_campaign(
                maker, uuid.UUID(campaign_id), client=client, limiter=RedisRateLimiter(redis), max_batches=max_batches
            )
        finally:
            if http is not None:
                await http.aclose()
            try:
                await lock.release()
            finally:
                await redis.aclose()
        out = {"sent": res.sent, "failed": res.failed, "skipped": res.skipped, "retry": res.retry_scheduled}
        if res.finished or res.stopped:
            return out | {"status": "finished" if res.finished else "stopped"}
        countdown = 0.0
        if res.retry_at is not None:
            countdown = max(1.0, (res.retry_at - datetime.now(UTC)).total_seconds())
        run_campaign_task.apply_async(args=[campaign_id], countdown=countdown)
        return out | {"status": "continued", "countdown": countdown}

    return _run_async(go)


@celery_app.task(name="campaigns.dispatch_scheduled", ignore_result=True)
def dispatch_scheduled() -> dict[str, Any]:
    """Zamanı gelen kampanyaları başlatır; çalışan ama görevi düşmüş kampanyaları yeniden kuyruğa alır."""
    from sqlalchemy import select

    from app.models import Campaign
    from app.models.enums import CampaignStatus
    from app.services.campaigns import CampaignError, due_scheduled, start_campaign

    async def go(maker: async_sessionmaker[AsyncSession]) -> dict[str, Any]:
        started, failed = [], []
        async with maker() as db:
            for c in await due_scheduled(db, datetime.now(UTC)):
                try:
                    await start_campaign(db, c)
                    started.append(str(c.id))
                except CampaignError as e:
                    c.status, c.error = CampaignStatus.FAILED, str(e)
                    failed.append(str(c.id))
            await db.commit()
            running = [
                str(i)
                for i in (
                    await db.execute(select(Campaign.id).where(Campaign.status == CampaignStatus.RUNNING))
                ).scalars()
            ]
        return {"started": started, "failed": failed, "running": running}

    result = _run_async(go)
    # Kilit sayesinde zaten çalışan kampanya için ikinci bir gönderici başlamaz
    for cid in result["running"]:
        run_campaign_task.delay(cid)
    return result


@celery_app.task(name="flows.expire_runs", ignore_result=True)
def expire_flow_runs() -> int:
    from app.flows.engine import expire_runs

    async def go(maker: async_sessionmaker[AsyncSession]) -> int:
        async with maker() as db:
            n = await expire_runs(db, datetime.now(UTC))
            await db.commit()
            return n

    return _run_async(go)


@celery_app.task(name="system.health_check", ignore_result=True)
def health_check() -> list[dict[str, Any]]:
    """Sistem sağlığını kontrol eder, sorun varsa merkez yöneticilerini uyarır (bkz. app.services.health)."""
    from app.services.health import as_dicts, check_and_alert

    async def go(maker: async_sessionmaker[AsyncSession]) -> list[dict[str, Any]]:
        s = get_settings()
        redis = aioredis.from_url(s.redis_url)
        try:
            async with maker() as db, httpx.AsyncClient(timeout=10.0) as http:
                return as_dicts(await check_and_alert(db, redis, s, http))
        finally:
            await redis.aclose()

    return _run_async(go)


MEDIA_NOT_FOUND = "Dosya Meta'dan alınamadı (süresi dolmuş olabilir)."
MEDIA_TEMP_FAILED = "Dosya geçici olarak alınamadı; birkaç denemeden sonra vazgeçildi."
MEDIA_MAX_RETRIES = 3


async def _mark_media_error(db: AsyncSession, msg: Any, text: str) -> None:
    msg.content = {**msg.content, "media_error": text}


async def _fetch(db: AsyncSession, message_id: uuid.UUID, client: Any = None) -> None:
    """Gelen medyayı indirip saklar, `content["asset_id"]` yazar. Kalıcı hatada `content["media_error"]` yazılır;
    geçici hata (`WhatsAppApiError.retryable`) çağırana fırlatılır ki görev tekrar denesin."""
    from app.models import Message
    from app.services.media import MediaValidationError, store_media
    from app.whatsapp.client import get_whatsapp_client
    from app.whatsapp.errors import WhatsAppApiError

    msg = await db.get(Message, message_id)
    if msg is None or msg.content.get("asset_id"):
        return
    media_id = msg.content.get("media_id")
    if not media_id:
        await _mark_media_error(db, msg, MEDIA_NOT_FOUND)
        return
    client = client or get_whatsapp_client()
    try:
        data, _mime = await client.download_media(str(media_id))
    except WhatsAppApiError as e:
        if e.retryable:
            raise
        await _mark_media_error(db, msg, MEDIA_NOT_FOUND)
        return
    try:
        # Türü Meta'nın bildirdiği mime değil dosyanın baytları belirler (store_media ilk baytlara bakar)
        asset, _info = await store_media(
            db,
            client,
            data,
            f"{msg.type.value}-{str(media_id)[:16]}",
            created_by=None,
            for_template_example=False,
            upload_to_meta=False,
            source="inbound",
        )
    except MediaValidationError as e:
        await _mark_media_error(db, msg, str(e))
        return
    msg.content = {k: v for k, v in msg.content.items() if k != "media_error"} | {"asset_id": str(asset.id)}


async def _run_fetch(db: AsyncSession, message_id: uuid.UUID, client: Any, *, final: bool) -> Exception | None:
    """`_fetch`'i çalıştırır. Beklenmeyen/geçici her hata döndürülür (tekrar denenmek üzere); son denemede ise
    `media_error` yazılır ki mesaj sonsuza dek "Dosya alınıyor…" durumunda kalmasın."""
    from app.models import Message

    try:
        await _fetch(db, message_id, client)
        await db.commit()
        return None
    except Exception as e:
        await db.rollback()
        log.error("Gelen medya alınamadı (%s): %s", type(e).__name__, message_id)  # token/adres loglanmaz
        if not final:
            return e
    msg = await db.get(Message, message_id)
    if msg is not None:
        await _mark_media_error(db, msg, MEDIA_TEMP_FAILED)
    await db.commit()
    return None


@celery_app.task(
    name="media.fetch_inbound", bind=True, acks_late=True, ignore_result=True, max_retries=MEDIA_MAX_RETRIES
)
def fetch_inbound_media(self, message_id: str) -> None:
    mid = uuid.UUID(message_id)
    final = self.request.retries >= MEDIA_MAX_RETRIES

    async def go(maker: async_sessionmaker[AsyncSession]) -> Exception | None:
        client, http = _make_client()
        try:
            async with maker() as db:
                return await _run_fetch(db, mid, client, final=final)
        finally:
            if http is not None:
                await http.aclose()

    err = _run_async(go)
    if err is not None:
        # Üstel bekleme: 30 sn, 60 sn, 120 sn
        raise self.retry(exc=err, countdown=30 * 2**self.request.retries)
