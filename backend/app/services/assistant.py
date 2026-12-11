"""Yapay zekâ destekli şikâyet asistanı.

Karar ağacının işlemediği metin/fotoğraf/video mesajları webhook'tan sonra `ASSISTANT_DELAY_SEC` saniye
beklenerek (art arda gelen mesajlar tek seferde) işlenir:

  1. Konuşma görevlideyse (bot_active=false) hiçbir şey yapılmaz.
  2. Vatandaş "görevli" yazdıysa konuşma görevliye aktarılır, yapay zekâ çağrılmaz.
  3. Maskelenmiş metin yapay zekâya gönderilir; cevap şemaya göre şikâyet kaydına dönüşür.
  4. Cevap ancak otomatik cevap açık, güven >= 0.8 ve niyet şikâyet/soru/selamlaşma ise doğrudan gider;
     aksi halde taslak olarak kalır ve ilçe yöneticilerine bildirim düşer. Gerçek WhatsApp hattında sahte
     (mock) yapay zekâ çalışıyorsa otomatik cevap kapalı sayılır.
  5. Yapay zekâ hata verirse ya da bütçe dolduysa sabit alındı mesajı gider, şikâyet incelemeye düşer.

Yapay zekâya vatandaşın adı ve telefonu gitmez; metin `redact` ile maskelenir.
"""

from __future__ import annotations

import contextlib
import logging
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import AiBudgetExceeded, AiError, AiProvider, MockAiProvider, ensure_budget, record_usage, redact
from app.ai.prompts import ASSISTANT_SCHEMA, INTENTS, SYSTEM_PROMPT, build_user_prompt
from app.core.config import get_settings
from app.flows.engine import HANDOFF_KEYWORD, normalize, region_admins
from app.models import Authority, Complaint, Conversation, District, Member, Message, Notification, Province
from app.models.complaint import COMPLAINT_CATEGORIES
from app.models.enums import ComplaintStatus, ConversationStatus, MessageDirection, MessageType, Urgency
from app.services import messaging
from app.services.complaints import authority_covers_clause
from app.services.regions_data import neighborhoods_for
from app.utils.turkish import tr_lower
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.errors import WhatsAppError

log = logging.getLogger("app.assistant")

ASSISTANT_DELAY_SEC = 15
CONFIDENCE_THRESHOLD = 0.8
AUTO_INTENTS = frozenset({"complaint", "question", "greeting"})
# Soru, selamlaşma ve konu dışı mesajlar şikâyet açmaz ya da açık şikâyete eklenmez
NO_COMPLAINT_INTENTS = frozenset({"question", "greeting", "off_topic"})
# Açık (NEW) şikâyete ekleme yalnızca bu süre içinde açılmış şikâyetlere yapılır
COMPLAINT_REUSE_WINDOW = timedelta(hours=24)
GENERIC_CATEGORIES = (None, "Diğer")
# İşlenmemiş mesaj aranırken geriye bakılan süre (24 saatlik görüşme penceresi)
LOOKBACK = timedelta(hours=24)

INTRO_TEXT = (
    "Merhaba, ben Zafer Partisi Bakırköy'ün yapay zekâ destekli asistanıyım. "
    'İstediğiniz an "görevli" yazarak bir görevliye bağlanabilirsiniz.'
)
ACK_TEXT = "Mesajınızı aldık, bir görevlimiz en kısa sürede inceleyecek."
HANDOFF_TEXT = "Sizi bir görevlimize aktarıyorum."

REASON_AI_FAILED = "Yapay zekâ cevap veremedi"
REASON_BUDGET = "Yapay zekâ harcama sınırına ulaşıldı"
REASON_SENSITIVE = "Hassas konu: görevli incelemeli"
REASON_OFF_TOPIC = "Konu dışı mesaj"
REASON_LOW_CONFIDENCE = "Yapay zekâ cevabından emin değil"
REASON_AUTO_OFF = "Otomatik cevap kapalı"
REASON_MOCK_AI = "Gerçek WhatsApp hattında sahte (mock) yapay zekâ çalışıyor; otomatik cevap kapalı"
REASON_SEND_FAILED = "Cevap gönderilemedi"
REASON_NO_REPLY = "Yapay zekâ cevap metni üretmedi"
REASON_STAFF_TOOK_OVER = "Görevli konuşmayı devraldı"


@dataclass
class _Batch:
    messages: list[Message]
    text: str
    photos: int
    videos: int
    asset_ids: list[uuid.UUID]


# ------------------------------------------------------------------ yardımcılar
def _clean_str(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    value = value.strip()
    return value or None


def _canonical_neighborhood(value: Any, names: list[str] | None) -> str | None:
    """Yapay zekânın yazdığı mahalle adını listedeki resmî ada çevirir; listede yoksa None.
    Liste tanımlı değilse None: yapay zekânın serbest yazdığı yer bilgisi location_text alanında kalır,
    mahalle alanına yalnızca resmî listedeki adlar yazılır."""
    value = _clean_str(value)
    if value is None or not names:
        return None
    low = tr_lower(value)
    for n in names:
        if tr_lower(n) == low:
            return n
    # "Yeşilköy Mahallesi", "Yeşilköy Mah." gibi yazımlar: en uzun eşleşen ad
    for n in sorted(names, key=len, reverse=True):
        if low.startswith(tr_lower(n)):
            return n
    return None


def _confidence(value: Any) -> float:
    try:
        c = float(value)
    except (TypeError, ValueError):
        return 0.0
    if c != c:  # NaN
        return 0.0
    return min(1.0, max(0.0, c))


async def _pending_messages(db: AsyncSession, conv: Conversation) -> list[Message]:
    since = datetime.now(UTC) - LOOKBACK
    rows = (
        await db.execute(
            select(Message)
            .where(
                Message.conversation_id == conv.id,
                Message.direction == MessageDirection.INBOUND,
                Message.type.in_((MessageType.TEXT, MessageType.IMAGE, MessageType.VIDEO)),
                Message.created_at >= since,
                ~Message.content.has_key("assistant_done"),
                ~Message.content.has_key("handled_by_flow"),
            )
            .order_by(Message.created_at)
        )
    ).scalars()
    return list(rows)


def _batch(messages: list[Message]) -> _Batch:
    texts: list[str] = []
    photos = videos = 0
    assets: list[uuid.UUID] = []
    for m in messages:
        c = m.content or {}
        if m.type == MessageType.TEXT:
            texts.append(str(c.get("text") or ""))
        else:
            photos += m.type == MessageType.IMAGE
            videos += m.type == MessageType.VIDEO
            if c.get("caption"):
                texts.append(str(c["caption"]))
            if c.get("asset_id"):
                with contextlib.suppress(ValueError):
                    assets.append(uuid.UUID(str(c["asset_id"])))
    return _Batch(messages, "\n".join(t for t in texts if t.strip()), photos, videos, assets)


def _mark_done(messages: list[Message]) -> None:
    for m in messages:
        m.content = {**(m.content or {}), "assistant_done": True}


async def _notify(db: AsyncSession, conv: Conversation, *, type_: str, title: str, body: str, link: str) -> None:
    for u in await region_admins(db, conv.province_id, conv.district_id):
        db.add(Notification(user_id=u.id, type=type_, title=title, body=body[:500], link=link))


async def _send(db: AsyncSession, client: WhatsAppClient, member: Member, conv: Conversation, body: str) -> bool:
    """Cevabı gönderir; ilk asistan cevabının başına tanıtım cümlesi eklenir. Başarısızsa False."""
    with_intro = conv.assistant_intro_sent_at is None
    text = f"{INTRO_TEXT}\n\n{body}" if with_intro else body
    try:
        msg = await messaging.send_text(db, client, member, text)
    except WhatsAppError as e:  # pencere kapalı, silinmiş üye vb.
        log.warning("Asistan cevabı gönderilemedi (conv=%s): %s", conv.id, e)
        return False
    if msg.error:
        return False
    if with_intro:
        conv.assistant_intro_sent_at = datetime.now(UTC)
    return True


async def _open_complaint(db: AsyncSession, member: Member, *, lock: bool = False) -> Complaint | None:
    stmt = (
        select(Complaint)
        .where(
            Complaint.member_id == member.id,
            Complaint.status == ComplaintStatus.NEW,
            Complaint.created_at >= datetime.now(UTC) - COMPLAINT_REUSE_WINDOW,
        )
        .order_by(Complaint.created_at.desc())
        .limit(1)
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _lock_messages(db: AsyncSession, messages: list[Message]) -> list[Message]:
    """Mesajları kilitleyip yeniden okur. Yapay zekâ çağrısı sürerken medya indirme görevi `asset_id`
    yazmış olabilir; kilit sayesinde indirme görevi şikâyeti bu işlem bittikten sonra görür."""
    stmt = (
        select(Message)
        .where(Message.id.in_([m.id for m in messages]))
        .order_by(Message.created_at)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return list((await db.execute(stmt)).scalars())


async def _lock_conversation(db: AsyncSession, conversation_id: uuid.UUID) -> Conversation:
    stmt = (
        select(Conversation)
        .where(Conversation.id == conversation_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return (await db.execute(stmt)).scalar_one()


def _attach(complaint: Complaint, batch: _Batch) -> None:
    ids = list(complaint.message_ids or [])
    complaint.message_ids = ids + [m.id for m in batch.messages if m.id not in ids]
    assets = list(complaint.evidence_asset_ids or [])
    complaint.evidence_asset_ids = assets + [a for a in batch.asset_ids if a not in assets]


async def _region_context(db: AsyncSession, conv: Conversation) -> tuple[str | None, list[str] | None]:
    if conv.district_id is None:
        return None, None
    row = (
        await db.execute(
            select(Province.name, District.name)
            .join(District, District.province_id == Province.id)
            .where(District.id == conv.district_id)
        )
    ).first()
    if row is None:
        return None, None
    return f"{row[0]}/{row[1]}", neighborhoods_for(row[0], row[1])


async def _authorities(db: AsyncSession, conv: Conversation) -> list[Authority]:
    stmt = select(Authority).where(
        Authority.is_active.is_(True), authority_covers_clause(conv.province_id, conv.district_id)
    )
    return list((await db.execute(stmt.order_by(Authority.name))).scalars())


# ------------------------------------------------------------------ giriş noktası
async def process_conversation(
    db: AsyncSession, conversation_id: uuid.UUID, *, client: WhatsAppClient, ai: AiProvider
) -> Complaint | None:
    """Konuşmadaki işlenmemiş gelen mesajları tek seferde işler. Açılan/güncellenen şikâyeti döner."""
    conv = await db.get(Conversation, conversation_id)
    if conv is None or conv.status == ConversationStatus.RESOLVED:
        return None
    member = await db.get(Member, conv.member_id)
    if member is None or member.is_deleted:
        return None
    messages = await _pending_messages(db, conv)
    if not messages:
        return None

    if not conv.bot_active:
        # Görevli ilgileniyor; bu mesajlar daha sonra asistana yeniden toplanmasın
        _mark_done(messages)
        await db.commit()
        return None

    if any(m.type == MessageType.TEXT and normalize((m.content or {}).get("text")) == HANDOFF_KEYWORD
           for m in messages):  # fmt: skip
        await _handoff(db, client, member, conv)
        _mark_done(messages)
        await db.commit()
        return None

    batch = _batch(messages)
    existing = await _open_complaint(db, member)
    region, neighborhoods = await _region_context(db, conv)
    authorities = await _authorities(db, conv)
    names = [member.full_name] if member.full_name else []

    data: dict[str, Any] | None = None
    failure: str | None = None
    try:
        await ensure_budget(db)
        user = build_user_prompt(
            text=redact(batch.text, names=names),
            photos=batch.photos,
            videos=batch.videos,
            neighborhoods=neighborhoods,
            authorities=[{"id": str(a.id), "ad": a.name, "kategoriler": list(a.categories or [])} for a in authorities],
            open_complaint_summary=redact(existing.summary, names=names) if existing else None,
            region=region,
        )
        result = await ai.complete_json(system=SYSTEM_PROMPT, user=user, schema=ASSISTANT_SCHEMA)
        # Harcama, sonraki adımlar hata verse bile kaybolmasın diye hemen kaydedilir
        await record_usage(db, result)
        await db.commit()
        data = result.data
    except AiBudgetExceeded:
        failure = REASON_BUDGET
    except AiError as e:
        log.warning("Asistan yapay zekâ çağrısı başarısız (conv=%s): %s", conv.id, e)
        failure = REASON_AI_FAILED

    # Yapay zekâ çağrısı sürerken değişmiş olabilecek satırlar kilitlenip yeniden okunur: görevli konuşmayı
    # devralmış, medya inmiş ya da (kilit süresi dolup) başka bir iş aynı mesajları işlemiş olabilir
    conv = await _lock_conversation(db, conv.id)
    messages = [m for m in await _lock_messages(db, messages) if not (m.content or {}).get("assistant_done")]
    if not messages:
        await db.commit()
        return None
    batch = _batch(messages)
    existing = await _open_complaint(db, member, lock=True)
    if data is None:
        complaint = await _fallback(db, client, member, conv, batch, existing, failure or REASON_AI_FAILED, names)
    else:
        # Gerçek hatta sahte yapay zekânın cevabı vatandaşa gitmez: otomatik cevap kapalı sayılır
        mock_on_real_line = not get_settings().whatsapp_mock_mode and isinstance(ai, MockAiProvider)
        complaint = await _apply(
            db, client, member, conv, batch, existing, data, neighborhoods, authorities,
            auto_reply_blocked=REASON_MOCK_AI if mock_on_real_line else None,
        )  # fmt: skip
    _mark_done(messages)
    await db.commit()
    return complaint


async def _handoff(db: AsyncSession, client: WhatsAppClient, member: Member, conv: Conversation) -> None:
    conv.bot_active = False
    if messaging.service_window_open(member):
        try:
            await messaging.send_text(db, client, member, HANDOFF_TEXT)
        except WhatsAppError as e:
            log.warning("Görevliye aktarma mesajı gönderilemedi (conv=%s): %s", conv.id, e)
    await _notify(
        db, conv, type_="handoff", title="Vatandaş görevli istiyor",
        body=f"{member.full_name} bir görevliyle görüşmek istiyor.", link=f"/gelen-kutusu?k={conv.id}",
    )  # fmt: skip


async def _fallback(
    db: AsyncSession,
    client: WhatsAppClient,
    member: Member,
    conv: Conversation,
    batch: _Batch,
    existing: Complaint | None,
    reason: str,
    names: list[str],
) -> Complaint:
    # Özet panelde ve mercii e-postası taslağında görünür: vatandaşın adı ve telefonu maskelenir
    complaint = existing or Complaint(
        member_id=member.id,
        conversation_id=conv.id,
        province_id=conv.province_id,
        district_id=conv.district_id,
        summary=(redact(batch.text, names=names) if batch.text else "(Metinsiz medya mesajı)")[:1000],
    )
    if existing is None:
        db.add(complaint)
    _attach(complaint, batch)
    complaint.needs_review = True
    complaint.review_reason = reason
    await db.flush()
    if conv.bot_active:  # görevli devraldıysa vatandaşa asistan adına bir şey gitmez
        await _send(db, client, member, conv, ACK_TEXT)
    await _notify(
        db, conv, type_="complaint_review", title="Şikâyet incelenmeli", body=reason,
        link=f"/sikayetler/{complaint.id}",
    )  # fmt: skip
    return complaint


async def _apply(
    db: AsyncSession,
    client: WhatsAppClient,
    member: Member,
    conv: Conversation,
    batch: _Batch,
    existing: Complaint | None,
    data: dict[str, Any],
    neighborhoods: list[str] | None,
    authorities: list[Authority],
    *,
    auto_reply_blocked: str | None = None,
) -> Complaint | None:
    s = get_settings()
    intent = data.get("intent") if data.get("intent") in INTENTS else "sensitive"
    confidence = _confidence(data.get("confidence"))
    reply = _clean_str(data.get("reply_text"))

    complaint: Complaint | None = None
    if intent not in NO_COMPLAINT_INTENTS:
        category = data.get("category") if data.get("category") in COMPLAINT_CATEGORIES else "Diğer"
        try:
            urgency = Urgency(data.get("urgency"))
        except ValueError:
            urgency = Urgency.NORMAL
        allowed = {str(a.id): a.id for a in authorities}
        authority_id = allowed.get(str(data.get("authority_id") or "").strip())
        summary = _clean_str(data.get("summary")) or (batch.text or "(Metinsiz medya mesajı)")[:1000]
        if existing is not None and not (
            existing.category in GENERIC_CATEGORIES or category in GENERIC_CATEGORIES or category == existing.category
        ):
            existing = None  # farklı konu: ayrı şikâyet (başka merciye gidebilir)
        if existing is None:
            complaint = Complaint(
                member_id=member.id,
                conversation_id=conv.id,
                province_id=conv.province_id,
                district_id=conv.district_id,
                summary=summary,
            )
            db.add(complaint)
        else:
            complaint = existing
            if summary not in complaint.summary:
                complaint.summary = f"{complaint.summary}\n{summary}"
        # Var olan şikâyette yapay zekânın yeni değeri yalnızca boş alanları doldurur ("Diğer" boş sayılır)
        if complaint.category in GENERIC_CATEGORIES:
            complaint.category = category
        complaint.neighborhood = complaint.neighborhood or _canonical_neighborhood(
            data.get("neighborhood"), neighborhoods
        )
        complaint.location_text = complaint.location_text or _clean_str(data.get("location_text"))
        if existing is None or urgency == Urgency.HIGH:
            complaint.urgency = urgency
        complaint.authority_id = complaint.authority_id or authority_id
        complaint.email_subject = complaint.email_subject or _clean_str(data.get("email_subject"))
        complaint.email_body = complaint.email_body or _clean_str(data.get("email_body"))
        complaint.ai_confidence = confidence
        _attach(complaint, batch)
        await db.flush()

    auto_reply = s.assistant_auto_reply and auto_reply_blocked is None
    auto = auto_reply and confidence >= CONFIDENCE_THRESHOLD and intent in AUTO_INTENTS
    if conv.bot_active and auto and reply and await _send(db, client, member, conv, reply):
        return complaint

    if not conv.bot_active:
        reason = REASON_STAFF_TOOK_OVER
    elif auto_reply_blocked is not None:
        reason = auto_reply_blocked
    elif not s.assistant_auto_reply:
        reason = REASON_AUTO_OFF
    elif intent == "sensitive":
        reason = REASON_SENSITIVE
    elif intent == "off_topic":
        reason = REASON_OFF_TOPIC
    elif auto and not reply:
        reason = REASON_NO_REPLY
    elif auto:
        reason = REASON_SEND_FAILED
    else:
        reason = REASON_LOW_CONFIDENCE
    if complaint is not None:
        complaint.draft_reply = reply
        complaint.needs_review = True
        complaint.review_reason = reason
        link, title = f"/sikayetler/{complaint.id}", "Şikâyet incelenmeli"
    else:
        link, title = f"/gelen-kutusu?k={conv.id}", "Asistan cevabı onay bekliyor"
    body = reason + (f"\nTaslak cevap: {reply}" if reply else "")
    await _notify(db, conv, type_="complaint_review", title=title, body=body, link=link)
    return complaint
