"""Kampanya motoru: hedef kitle, başlatma (alıcıların oluşturulması) ve hız sınırlı gönderim.

Akış:
  DRAFT ──launch──▶ (scheduled_at gelecekteyse) SCHEDULED ──beat──▶ RUNNING ──▶ COMPLETED
                                              └──────────────(hemen)──▶ RUNNING
  RUNNING ⇄ PAUSED ; DRAFT/SCHEDULED/RUNNING/PAUSED ──▶ CANCELLED

KVKK kapısı iki kez uygulanır:
  1) Başlatmada: rızasız üyeler SKIPPED_NO_CONSENT, telefonsuz/silinmiş üyeler SKIPPED_INVALID olarak yazılır
     (raporda neden gönderilmediği görünür).
  2) Her gönderimden hemen önce: başlatmadan sonra rızasını geri alan üye de SKIPPED_NO_CONSENT olur.

Tekrar deneme: Meta'nın geçici hataları (hız sınırı, 5xx) üstel bekleme ile `campaign_max_attempts`
kadar denenir; kalıcı hatalar (ör. numara WhatsApp kullanmıyor) hemen FAILED olur.

Eşzamanlılık: alıcılar `FOR UPDATE SKIP LOCKED` ile "kiralanır" (QUEUED + kira süresi). Birden fazla
worker aynı kampanyayı işlese bile bir alıcı iki kez gönderilmez; çöken worker'ın kirası dolunca alıcı
tekrar işlenir.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, case, func, literal, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.models import Campaign, CampaignRecipient, Member, Template
from app.models.enums import CampaignStatus, RecipientStatus, TemplateStatus, UserRole
from app.rbac.scoping import scope_query
from app.schemas.members import MemberFilter
from app.services import messaging
from app.services.media import MediaReferenceError, resolve_media_ref
from app.services.rate_limit import Pacer, RateLimiter
from app.services.segments import apply_filter
from app.services.template_vars import STATIC_SOURCES, VariableResolutionError
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.errors import PayloadValidationError, WhatsAppError
from app.whatsapp.template_rules import validate_template

log = logging.getLogger("app.campaigns")

LEASE = timedelta(minutes=10)
EDITABLE = {CampaignStatus.DRAFT}
CANCELLABLE = {CampaignStatus.DRAFT, CampaignStatus.SCHEDULED, CampaignStatus.RUNNING, CampaignStatus.PAUSED}
TERMINAL_RECIPIENT = {
    RecipientStatus.SENT,
    RecipientStatus.DELIVERED,
    RecipientStatus.READ,
    RecipientStatus.FAILED,
    RecipientStatus.SKIPPED_NO_CONSENT,
    RecipientStatus.SKIPPED_INVALID,
}


class CampaignError(ValueError):
    pass


# ------------------------------------------------------------------ kapsam
@dataclass
class CampaignScope:
    """Kampanyanın bölgesi, onu oluşturanın yetki alanıdır; worker'da kullanıcı yokken de aynı kapsam uygulanır."""

    role: UserRole
    province_id: int | None
    district_id: int | None
    id: Any = None


def campaign_scope(c: Campaign) -> CampaignScope:
    if c.district_id is not None:
        return CampaignScope(UserRole.DISTRICT_ADMIN, c.province_id, c.district_id)
    if c.province_id is not None:
        return CampaignScope(UserRole.PROVINCE_ADMIN, c.province_id, None)
    return CampaignScope(UserRole.SUPER_ADMIN, None, None)


def campaign_filter(c: Campaign) -> MemberFilter:
    return MemberFilter.model_validate(c.segment_filters_snapshot or {})


def audience_query(c: Campaign, *columns: Any):
    stmt = select(*columns) if columns else select(Member)
    return apply_filter(scope_query(stmt, Member, campaign_scope(c)), campaign_filter(c))


# ------------------------------------------------------------------ doğrulama / özet
def readiness_errors(c: Campaign, template: Template) -> list[str]:
    """Başlatmadan önce: onaylı şablon, kampanya değerleri, medya ve carousel kartları."""
    errors: list[str] = []
    if template.status != TemplateStatus.APPROVED:
        errors.append(f"'{template.name}' şablonu onaylı değil (durum: {template.status.value}).")
    check = validate_template(messaging.template_definition(template))
    mapping = template.variable_mapping or {}
    values = c.variable_values or {}
    for var in check.variables:
        source = mapping.get(var)
        if source is None:
            if var not in values:
                errors.append(f"'{var}' değişkeni için kaynak eşleştirmesi veya kampanya değeri yok.")
        elif source in STATIC_SOURCES and not str(values.get(var, "")).strip():
            errors.append(f"'{var}' değişkeni için kampanya değeri girilmelidir.")
    overrides = c.media_overrides or {}
    header = next((x for x in template.components if x.get("type") == "HEADER"), None)
    if header and header.get("format") in ("IMAGE", "VIDEO", "DOCUMENT") and not overrides.get("header_media_id"):
        errors.append("Şablonun görsel/video başlığı için medya seçilmelidir.")
    carousel = next((x for x in template.components if x.get("type") == "CAROUSEL"), None)
    if carousel is not None:
        cards = overrides.get("cards") or []
        if len(cards) != len(carousel.get("cards", [])):
            errors.append(f"Carousel için {len(carousel.get('cards', []))} kart verisi girilmelidir.")
        elif any(not card.get("media_id") for card in cards):
            errors.append("Her carousel kartı için görsel/video seçilmelidir.")
    return errors


async def audience_summary(db: AsyncSession, c: Campaign) -> dict[str, int]:
    sub = audience_query(c, Member.id, Member.phone, Member.opt_in_status).subquery()
    row = (
        await db.execute(
            select(
                func.count(),
                func.count().filter(and_(sub.c.opt_in_status.is_(True), sub.c.phone.is_not(None))),
                func.count().filter(sub.c.opt_in_status.is_(False)),
                func.count().filter(sub.c.phone.is_(None)),
            ).select_from(sub)
        )
    ).one()
    return {"total": row[0], "eligible": row[1], "no_consent": row[2], "invalid": row[3]}


# ------------------------------------------------------------------ başlatma
async def materialize_recipients(db: AsyncSession, c: Campaign) -> int:
    """Hedef kitleyi tek bir INSERT … SELECT ile alıcı tablosuna yazar (100 binlerce üyede de hızlı)."""
    status_expr = case(
        (Member.phone.is_(None), literal(RecipientStatus.SKIPPED_INVALID.value)),
        (Member.opt_in_status.is_(False), literal(RecipientStatus.SKIPPED_NO_CONSENT.value)),
        else_=literal(RecipientStatus.PENDING.value),
    )
    # id açıkça üretilir: aksi halde SQLAlchemy Python tarafı varsayılanını tek değer olarak tüm satırlara yazar
    src = audience_query(
        c,
        func.gen_random_uuid(),
        literal(c.id, type_=CampaignRecipient.campaign_id.type),
        Member.id,
        Member.phone,
        status_expr.cast(CampaignRecipient.status.type),
    )
    stmt = (
        insert(CampaignRecipient)
        .from_select(["id", "campaign_id", "member_id", "phone_snapshot", "status"], src)
        .on_conflict_do_nothing(constraint="uq_campaign_recipients_campaign_member")
    )
    result = await db.execute(stmt)
    return result.rowcount or 0


async def start_campaign(db: AsyncSession, c: Campaign, now: datetime | None = None) -> int:
    now = now or datetime.now(UTC)
    if c.status not in (CampaignStatus.DRAFT, CampaignStatus.SCHEDULED):
        raise CampaignError(f"Kampanya bu durumda başlatılamaz: {c.status.value}.")
    template = await db.get(Template, c.template_id)
    if template is None:
        raise CampaignError("Şablon bulunamadı.")
    errors = readiness_errors(c, template)
    if errors:
        raise CampaignError("; ".join(errors))
    count = await materialize_recipients(db, c)
    c.status = CampaignStatus.RUNNING
    c.started_at = now
    await db.flush()
    return count


# ------------------------------------------------------------------ gönderim döngüsü
@dataclass
class RunResult:
    sent: int = 0
    failed: int = 0
    skipped: int = 0
    retry_scheduled: int = 0
    finished: bool = False
    stopped: bool = False  # duraklatıldı/iptal edildi
    retry_at: datetime | None = None
    errors: list[str] = field(default_factory=list)


Now = Callable[[], datetime]
Sleep = Callable[[float], Awaitable[None]]


async def _claim(db: AsyncSession, campaign_id: uuid.UUID, now: datetime, limit: int) -> list[uuid.UUID]:
    due = (
        select(CampaignRecipient.id)
        .where(
            CampaignRecipient.campaign_id == campaign_id,
            or_(
                and_(
                    CampaignRecipient.status == RecipientStatus.PENDING,
                    or_(CampaignRecipient.next_attempt_at.is_(None), CampaignRecipient.next_attempt_at <= now),
                ),
                # Kirası dolmuş (worker çökmüş) alıcılar
                and_(CampaignRecipient.status == RecipientStatus.QUEUED, CampaignRecipient.next_attempt_at <= now),
            ),
        )
        .order_by(CampaignRecipient.created_at, CampaignRecipient.id)
        .limit(limit)
        .with_for_update(skip_locked=True)
    )
    ids = list((await db.execute(due)).scalars())
    if ids:
        await db.execute(
            update(CampaignRecipient)
            .where(CampaignRecipient.id.in_(ids))
            .values(status=RecipientStatus.QUEUED, next_attempt_at=now + LEASE)
        )
    await db.commit()
    return ids


async def _media_for(db: AsyncSession, c: Campaign) -> tuple[dict | None, dict[int, str], list[dict]]:
    o = c.media_overrides or {}
    header = await resolve_media_ref(db, o.get("header_media_id"))
    button_params = {int(k): v for k, v in (o.get("button_params") or {}).items()}
    cards = [
        {
            "media": await resolve_media_ref(db, card.get("media_id")),
            "values": card.get("values") or {},
            "button_params": {int(k): v for k, v in (card.get("button_params") or {}).items()},
        }
        for card in o.get("cards") or []
    ]
    return header, button_params, cards


async def _send_one(
    db: AsyncSession,
    client: WhatsAppClient,
    c: Campaign,
    template: Template,
    rec: CampaignRecipient,
    media: tuple[dict | None, dict[int, str], list[dict]],
    now: datetime,
    result: RunResult,
) -> None:
    s = get_settings()
    member = await db.get(Member, rec.member_id)
    if member is None or member.is_deleted or not member.phone:
        rec.status, rec.next_attempt_at = RecipientStatus.SKIPPED_INVALID, None
        result.skipped += 1
        return
    if not member.opt_in_status:  # başlatmadan sonra rıza geri alınmış olabilir
        rec.status, rec.next_attempt_at = RecipientStatus.SKIPPED_NO_CONSENT, None
        result.skipped += 1
        return

    header, button_params, cards = media
    rec.attempts += 1
    try:
        msg = await messaging.send_template(
            db,
            client,
            member,
            template,
            values=c.variable_values,
            header_media=header,
            button_params=button_params,
            cards=cards or None,
            campaign_id=c.id,
        )
    except (VariableResolutionError, PayloadValidationError) as e:
        rec.status, rec.next_attempt_at = RecipientStatus.FAILED, None
        rec.last_error = {"code": "INVALID_PAYLOAD", "errors": e.errors}
        result.failed += 1
        return
    except WhatsAppError as e:
        rec.status, rec.next_attempt_at = RecipientStatus.FAILED, None
        rec.last_error = {"code": "WHATSAPP_ERROR", "message": str(e)}
        result.failed += 1
        return

    if msg.wamid:
        rec.status, rec.wamid, rec.sent_at, rec.next_attempt_at = RecipientStatus.SENT, msg.wamid, now, None
        rec.phone_snapshot = member.phone
        rec.last_error = None
        result.sent += 1
        return

    rec.last_error = msg.error
    if (msg.error or {}).get("retryable") and rec.attempts < s.campaign_max_attempts:
        rec.status = RecipientStatus.PENDING
        rec.next_attempt_at = now + timedelta(seconds=s.campaign_retry_base_sec * 2 ** (rec.attempts - 1))
        result.retry_scheduled += 1
    else:
        rec.status, rec.next_attempt_at = RecipientStatus.FAILED, None
        result.failed += 1


async def run_campaign(
    maker: async_sessionmaker[AsyncSession],
    campaign_id: uuid.UUID,
    *,
    client: WhatsAppClient,
    limiter: RateLimiter,
    now: Now = lambda: datetime.now(UTC),
    sleep: Sleep | None = None,
    max_batches: int | None = None,
) -> RunResult:
    """Kampanyanın bekleyen alıcılarını hız sınırına uyarak gönderir.

    Dönüş: bitti (finished), durduruldu (stopped) veya `retry_at` zamanında yeniden çağrılmalı.
    Her mesajdan sonra commit edilir: süreç yarıda kesilirse gönderilenler kaybolmaz.
    """
    s = get_settings()
    result = RunResult()
    pacer: Pacer | None = None
    rate_key = s.whatsapp_phone_number_id or "mock"
    batches = 0
    while max_batches is None or batches < max_batches:
        batches += 1
        async with maker() as db:
            c = await db.get(Campaign, campaign_id)
            if c is None or c.status != CampaignStatus.RUNNING:
                result.stopped = True
                return result
            if pacer is None:
                kwargs = {"sleep": sleep} if sleep else {}
                pacer = Pacer(c.rate_limit_per_sec, **kwargs)
            ids = await _claim(db, c.id, now(), s.campaign_batch_size)
            if not ids:
                return await _finish_or_wait(db, c, now(), result)

            template = await db.get(Template, c.template_id)
            try:
                media = await _media_for(db, c)
            except MediaReferenceError as e:
                return await _fail_campaign(db, c, str(e), result)
            if template is None or template.status != TemplateStatus.APPROVED:
                return await _fail_campaign(db, c, "Şablon bulunamadı veya onayı kaldırılmış.", result)

            for rec_id in ids:
                # Duraklatma/iptal her mesajdan önce kontrol edilir
                status = (await db.execute(select(Campaign.status).where(Campaign.id == c.id))).scalar_one()
                if status != CampaignStatus.RUNNING:
                    await db.execute(
                        update(CampaignRecipient)
                        .where(
                            CampaignRecipient.campaign_id == c.id, CampaignRecipient.status == RecipientStatus.QUEUED
                        )
                        .values(status=RecipientStatus.PENDING, next_attempt_at=None)
                    )
                    await db.commit()
                    result.stopped = True
                    return result
                rec = await db.get(CampaignRecipient, rec_id)
                if rec is None or rec.status != RecipientStatus.QUEUED:
                    continue
                await pacer.wait()
                await limiter.acquire(rate_key, s.whatsapp_global_rate_per_sec)
                await _send_one(db, client, c, template, rec, media, now(), result)
                await db.commit()
    return result


async def _finish_or_wait(db: AsyncSession, c: Campaign, now: datetime, result: RunResult) -> RunResult:
    next_at = (
        await db.execute(
            select(func.min(CampaignRecipient.next_attempt_at)).where(
                CampaignRecipient.campaign_id == c.id,
                CampaignRecipient.status.in_([RecipientStatus.PENDING, RecipientStatus.QUEUED]),
            )
        )
    ).scalar_one()
    if next_at is not None:
        result.retry_at = next_at
        await db.rollback()
        return result
    c.status = CampaignStatus.COMPLETED
    c.completed_at = now
    await db.commit()
    result.finished = True
    return result


async def _fail_campaign(db: AsyncSession, c: Campaign, error: str, result: RunResult) -> RunResult:
    await db.execute(
        update(CampaignRecipient)
        .where(CampaignRecipient.campaign_id == c.id, CampaignRecipient.status == RecipientStatus.QUEUED)
        .values(status=RecipientStatus.PENDING, next_attempt_at=None)
    )
    c.status = CampaignStatus.FAILED
    c.error = error
    await db.commit()
    result.errors.append(error)
    result.stopped = True
    return result


# ------------------------------------------------------------------ durum değişiklikleri
def pause(c: Campaign) -> None:
    if c.status != CampaignStatus.RUNNING:
        raise CampaignError("Yalnızca çalışan kampanya duraklatılabilir.")
    c.status = CampaignStatus.PAUSED


def resume(c: Campaign) -> None:
    if c.status != CampaignStatus.PAUSED:
        raise CampaignError("Yalnızca duraklatılmış kampanya devam ettirilebilir.")
    c.status = CampaignStatus.RUNNING


async def cancel(db: AsyncSession, c: Campaign) -> None:
    if c.status not in CANCELLABLE:
        raise CampaignError(f"Kampanya bu durumda iptal edilemez: {c.status.value}.")
    c.status = CampaignStatus.CANCELLED
    c.completed_at = datetime.now(UTC)


async def due_scheduled(db: AsyncSession, now: datetime) -> list[Campaign]:
    return list(
        (
            await db.execute(
                select(Campaign)
                .where(Campaign.status == CampaignStatus.SCHEDULED, Campaign.scheduled_at <= now)
                .with_for_update(skip_locked=True)
            )
        ).scalars()
    )


# ------------------------------------------------------------------ rapor
async def campaign_stats(db: AsyncSession, c: Campaign) -> dict[str, Any]:
    counts = dict(
        (
            await db.execute(
                select(CampaignRecipient.status, func.count())
                .where(CampaignRecipient.campaign_id == c.id)
                .group_by(CampaignRecipient.status)
            )
        ).all()
    )
    by_status = {st.value: counts.get(st, 0) for st in RecipientStatus}
    total = sum(by_status.values())
    replied = (
        await db.execute(
            select(func.count()).where(CampaignRecipient.campaign_id == c.id, CampaignRecipient.replied_at.is_not(None))
        )
    ).scalar_one()
    buttons = dict(
        (
            await db.execute(
                select(CampaignRecipient.button_payload, func.count())
                .where(CampaignRecipient.campaign_id == c.id, CampaignRecipient.button_payload.is_not(None))
                .group_by(CampaignRecipient.button_payload)
            )
        ).all()
    )
    sent_like = by_status["SENT"] + by_status["DELIVERED"] + by_status["READ"]
    delivered_like = by_status["DELIVERED"] + by_status["READ"]

    def rate(a: int, b: int) -> float:
        return round(a / b, 4) if b else 0.0

    return {
        "total": total,
        "by_status": by_status,
        "sent": sent_like,
        "delivered": delivered_like,
        "read": by_status["READ"],
        "failed": by_status["FAILED"],
        "skipped_no_consent": by_status["SKIPPED_NO_CONSENT"],
        "skipped_invalid": by_status["SKIPPED_INVALID"],
        "pending": by_status["PENDING"] + by_status["QUEUED"],
        "replied": replied,
        "button_clicks": buttons,
        "delivery_rate": rate(delivered_like, sent_like),
        "read_rate": rate(by_status["READ"], sent_like),
        "reply_rate": rate(replied, sent_like),
    }


# ------------------------------------------------------------------ kuyruğa alma
_dispatcher: Callable[[uuid.UUID], None] | None = None


def set_dispatcher(fn: Callable[[uuid.UUID], None] | None) -> None:
    """Testlerde Celery yerine kaydedici/doğrudan çalıştırıcı takmak için."""
    global _dispatcher
    _dispatcher = fn


def dispatch(campaign_id: uuid.UUID) -> None:
    if _dispatcher is not None:
        _dispatcher(campaign_id)
        return
    from app.workers.tasks import run_campaign_task

    try:
        run_campaign_task.delay(str(campaign_id))
    except Exception:  # noqa: BLE001 — kuyruk erişilemezse beat zamanlayıcısı kampanyayı 30 sn içinde alır
        log.exception("Kampanya kuyruğa alınamadı: %s", campaign_id)
