"""Sistem sağlığı kontrolleri ve merkez yöneticilerine uyarı.

Beat her 5 dakikada `system.health_check` görevini çalıştırır. Bir kontrol sorunlu hâle geçtiğinde
merkez yöneticilerine panel bildirimi gider ve hata loglanır (SENTRY_DSN tanımlıysa oraya da düşer).
Aynı sorun için en fazla 6 saatte bir uyarı verilir; sorun düzelince sayaç sıfırlanır.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

import httpx
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.usage import month_spend
from app.core.config import Settings
from app.models import Message, Notification, User, WebhookEvent
from app.models.enums import MessageDirection, MessageStatus, UserRole
from app.whatsapp import diagnostics

log = logging.getLogger("app.health")

State = Literal["ok", "warn", "error"]

LAST_RUN_KEY = "health:last_run"
ALERT_KEY = "health:alert:{}"
ALERT_TTL_SEC = 6 * 3600
QUEUE_WARN = 1000
META_FAIL_MIN = 10
META_FAIL_RATIO = 0.2
WEBHOOK_ERROR_MIN = 5
CHECK_STALE_MIN = 15
BACKUP_GRACE_HOURS = 6
AI_BUDGET_WARN_RATIO = 0.8


@dataclass(slots=True)
class Check:
    key: str
    label: str
    state: State
    detail: str


async def _queue(redis: Any) -> Check:
    try:
        n = int(await redis.llen("celery"))
    except Exception as e:  # noqa: BLE001
        return Check("queue", "İş kuyruğu", "error", f"Redis'e ulaşılamadı ({type(e).__name__}).")
    if n >= QUEUE_WARN:
        return Check("queue", "İş kuyruğu", "warn", f"Kuyrukta {n} iş bekliyor; gönderimler gecikebilir.")
    return Check("queue", "İş kuyruğu", "ok", f"Kuyrukta {n} iş bekliyor.")


async def _worker(redis: Any, now: datetime) -> Check:
    raw = await redis.get(LAST_RUN_KEY)
    if not raw:
        return Check("worker", "Arka plan işleri", "warn", "Kontrol görevi henüz hiç çalışmadı.")
    last = datetime.fromisoformat(raw.decode() if isinstance(raw, bytes) else raw)
    if now - last > timedelta(minutes=CHECK_STALE_MIN):
        return Check(
            "worker",
            "Arka plan işleri",
            "error",
            f"Arka plan işleri {int((now - last).total_seconds() // 60)} dakikadır çalışmıyor; "
            "kampanyalar ve zamanlanmış işler durmuş olabilir (worker ve beat servislerini kontrol edin).",
        )
    return Check("worker", "Arka plan işleri", "ok", "Çalışıyor.")


async def _meta_failures(db: AsyncSession, since: datetime) -> Check:
    total, failed = (
        await db.execute(
            select(func.count(), func.count().filter(Message.status == MessageStatus.FAILED)).where(
                Message.direction == MessageDirection.OUTBOUND, Message.created_at >= since
            )
        )
    ).one()
    if failed >= META_FAIL_MIN and total and failed / total >= META_FAIL_RATIO:
        return Check(
            "meta_failures",
            "WhatsApp gönderimleri",
            "error",
            f"Son 1 saatte {total} gönderimin {failed} tanesi başarısız (%{round(100 * failed / total)}).",
        )
    return Check("meta_failures", "WhatsApp gönderimleri", "ok", f"Son 1 saatte {total} gönderim, {failed} başarısız.")


async def _webhook_errors(db: AsyncSession, since: datetime) -> Check:
    n = (
        await db.execute(select(func.count()).where(WebhookEvent.received_at >= since, WebhookEvent.error.is_not(None)))
    ).scalar_one()
    if n >= WEBHOOK_ERROR_MIN:
        return Check("webhook", "Gelen mesaj işleme", "error", f"Son 1 saatte {n} gelen olay işlenemedi.")
    return Check("webhook", "Gelen mesaj işleme", "ok", f"Son 1 saatte {n} işlenemeyen olay.")


def _backup(s: Settings, now: datetime) -> Check | None:
    if not s.backup_status_file:
        return None
    path = Path(s.backup_status_file)
    try:
        last = datetime.fromisoformat(path.read_text().strip().replace("Z", "+00:00"))
    except FileNotFoundError:
        return Check("backup", "Yedekleme", "warn", "Henüz başarılı bir yedek alınmadı.")
    except (OSError, ValueError) as e:
        return Check("backup", "Yedekleme", "error", f"Yedek durumu okunamadı ({type(e).__name__}).")
    hours = s.backup_interval_hours + BACKUP_GRACE_HOURS
    if now - last > timedelta(hours=hours):
        return Check(
            "backup", "Yedekleme", "error", f"Son başarılı yedek {last:%d.%m.%Y %H:%M} UTC; {hours} saatten eski."
        )
    return Check("backup", "Yedekleme", "ok", f"Son başarılı yedek {last:%d.%m.%Y %H:%M} UTC.")


async def _meta_token(s: Settings, http: httpx.AsyncClient) -> Check | None:
    if s.whatsapp_mock_mode:
        return None
    phone = (await diagnostics.check_graph(s, http))["phone"]
    if phone is None:
        return Check("meta_token", "Meta bağlantısı", "error", "Numara kimliği ya da erişim anahtarı girilmemiş.")
    if not phone["ok"]:
        return Check("meta_token", "Meta bağlantısı", "error", phone["error"])
    return Check("meta_token", "Meta bağlantısı", "ok", f"{phone.get('display_phone_number')} bağlı.")


async def _ai_budget(db: AsyncSession, s: Settings, now: datetime) -> Check:
    spent = await month_spend(db, now)
    budget = s.ai_monthly_budget_usd
    ratio = spent / budget if budget > 0 else float("inf")
    detail = f"Bu ay ${spent:.2f} harcandı, aylık sınır ${budget:.2f}"
    if ratio >= 1:
        return Check("ai_budget", "Yapay zekâ harcaması", "error", f"{detail}; sınır doldu, yapay zekâ kullanılmıyor.")
    if ratio >= AI_BUDGET_WARN_RATIO:
        return Check("ai_budget", "Yapay zekâ harcaması", "warn", f"{detail} (%{int(ratio * 100)}); sınıra yaklaşıldı.")
    return Check("ai_budget", "Yapay zekâ harcaması", "ok", f"{detail}.")


async def run_checks(
    db: AsyncSession, redis: Any, s: Settings, http: httpx.AsyncClient, now: datetime | None = None
) -> list[Check]:
    now = now or datetime.now(UTC)
    hour_ago = now - timedelta(hours=1)
    checks: list[Check | None] = [
        await _worker(redis, now),
        await _queue(redis),
        await _meta_token(s, http),
        await _meta_failures(db, hour_ago),
        await _webhook_errors(db, hour_ago),
        _backup(s, now),
        await _ai_budget(db, s, now),
    ]
    return [c for c in checks if c is not None]


async def check_and_alert(db: AsyncSession, redis: Any, s: Settings, http: httpx.AsyncClient) -> list[Check]:
    """Kontrolleri çalıştırır, görevin canlı olduğunu işaretler ve yeni sorunlar için uyarı üretir."""
    now = datetime.now(UTC)
    await redis.set(LAST_RUN_KEY, now.isoformat())
    checks = [c for c in await run_checks(db, redis, s, http, now) if c.key != "worker"]
    admins: list[User] | None = None
    for c in checks:
        key = ALERT_KEY.format(c.key)
        if c.state == "ok":
            await redis.delete(key)
            continue
        if not await redis.set(key, now.isoformat(), nx=True, ex=ALERT_TTL_SEC):
            continue  # aynı sorun için yakın zamanda uyarıldı
        log.error("Sistem uyarısı [%s] %s: %s", c.key, c.label, c.detail)
        if admins is None:
            admins = list(
                (
                    await db.execute(select(User).where(User.role == UserRole.SUPER_ADMIN, User.is_active.is_(True)))
                ).scalars()
            )
        for u in admins:
            db.add(
                Notification(
                    user_id=u.id,
                    type="system",
                    title=f"Sistem uyarısı: {c.label}",
                    body=c.detail,
                    link="/sistem-sagligi",
                )
            )
    await db.commit()
    return checks


def as_dicts(checks: list[Check]) -> list[dict[str, Any]]:
    return [asdict(c) for c in checks]
