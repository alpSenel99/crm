"""Gelen webhook olaylarının işlenmesi: mesajlar, buton yanıtları ve teslim durumları (wamid üzerinden)."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.models import CampaignRecipient, Conversation, District, Member, Message, Province
from app.models.enums import (
    ConversationStatus,
    MembershipStatus,
    MessageDirection,
    MessageStatus,
    MessageType,
    RecipientStatus,
)
from app.services.messaging import get_or_open_conversation
from app.utils.phone import normalize_phone
from app.utils.turkish import search_key

log = logging.getLogger("app.webhook")

MESSAGE_RANK = {
    MessageStatus.PENDING: 0,
    MessageStatus.SENT: 1,
    MessageStatus.DELIVERED: 2,
    MessageStatus.READ: 3,
}
RECIPIENT_RANK = {
    RecipientStatus.PENDING: 0,
    RecipientStatus.QUEUED: 0,
    RecipientStatus.SENT: 1,
    RecipientStatus.DELIVERED: 2,
    RecipientStatus.READ: 3,
}
STATUS_MAP = {
    "sent": (MessageStatus.SENT, RecipientStatus.SENT),
    "delivered": (MessageStatus.DELIVERED, RecipientStatus.DELIVERED),
    "read": (MessageStatus.READ, RecipientStatus.READ),
    "failed": (MessageStatus.FAILED, RecipientStatus.FAILED),
}


@dataclass
class InboundEvent:
    """Faz 3'teki karar ağacı motoruna iletilecek normalize gelen mesaj."""

    member_id: uuid.UUID
    conversation_id: uuid.UUID
    message_id: uuid.UUID
    type: MessageType
    text: str | None = None
    reply_id: str | None = None
    context_wamid: str | None = None
    # Bir karar ağacı akışı mesajı işlediyse (başladı ya da devam etti) True; işaretsizler asistana gider
    handled_by_flow: bool = False


ASSISTANT_TYPES = (MessageType.TEXT, MessageType.IMAGE, MessageType.VIDEO)


@dataclass
class ProcessSummary:
    messages: int = 0
    duplicates: int = 0
    statuses: int = 0
    unknown_statuses: int = 0
    events: list[InboundEvent] = field(default_factory=list)
    media_message_ids: list[uuid.UUID] = field(default_factory=list)
    # Yapay zekâ asistanının bakacağı konuşmalar (sıralı, tekrarsız)
    assistant_conversation_ids: list[uuid.UUID] = field(default_factory=list)


InboundHook = Callable[[AsyncSession, InboundEvent], Awaitable[None]]
_inbound_hooks: list[InboundHook] = []


def register_inbound_hook(hook: InboundHook) -> None:
    """Karar ağacı motoru (Faz 3) gelen mesajları buradan dinler."""
    if hook not in _inbound_hooks:
        _inbound_hooks.append(hook)


def _ts(value: Any) -> datetime:
    try:
        return datetime.fromtimestamp(int(value), UTC)
    except (TypeError, ValueError):
        return datetime.now(UTC)


def _parse_inbound(m: dict[str, Any]) -> tuple[MessageType, dict[str, Any], str | None, str | None]:
    """→ (tip, içerik, metin, yanıt_id)"""
    mtype = m.get("type")
    if mtype == "text":
        body = m.get("text", {}).get("body", "")
        return MessageType.TEXT, {"text": body}, body, None
    if mtype == "interactive":
        inter = m.get("interactive", {})
        if inter.get("type") == "button_reply":
            br = inter.get("button_reply", {})
            return (
                MessageType.BUTTON_REPLY,
                {"id": br.get("id"), "title": br.get("title")},
                br.get("title"),
                br.get("id"),
            )
        if inter.get("type") == "list_reply":
            lr = inter.get("list_reply", {})
            content = {"id": lr.get("id"), "title": lr.get("title"), "description": lr.get("description")}
            return MessageType.LIST_REPLY, content, lr.get("title"), lr.get("id")
    if mtype == "button":
        btn = m.get("button", {})
        content = {"payload": btn.get("payload"), "text": btn.get("text"), "from_template": True}
        return MessageType.BUTTON_REPLY, content, btn.get("text"), btn.get("payload")
    if mtype in ("image", "video"):
        media = m.get(mtype, {})
        content = {"media_id": media.get("id"), "mime_type": media.get("mime_type"), "caption": media.get("caption")}
        return MessageType(mtype), content, media.get("caption"), None
    return MessageType.SYSTEM, {"unsupported_type": mtype}, None, None


async def resolve_default_region(db: AsyncSession) -> tuple[int | None, int | None]:
    """WHATSAPP_DEFAULT_DISTRICT ("İl/İlçe") → (province_id, district_id). Ayar yok ya da eşleşmezse (None, None)."""
    setting = get_settings().whatsapp_default_district
    if not setting:
        return None, None
    province_name, _, district_name = (part.strip() for part in setting.partition("/"))
    row = (
        await db.execute(
            select(Province.id, District.id)
            .join(District, District.province_id == Province.id)
            .where(Province.name == province_name, District.name == district_name)
        )
    ).first()
    if row is None:
        log.error("WHATSAPP_DEFAULT_DISTRICT=%r hiçbir il/ilçe ile eşleşmedi; yeni kişiler bölgesiz kalacak.", setting)
        return None, None
    return row[0], row[1]


async def _find_or_create_member(db: AsyncSession, raw_phone: str, profile_name: str | None) -> Member:
    phone = normalize_phone(raw_phone) or raw_phone
    member = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one_or_none()
    if member is None:
        name = (profile_name or "").strip() or "WhatsApp Kişisi"
        province_id, district_id = await resolve_default_region(db)
        member = Member(
            full_name=name,
            search_key=search_key(name),
            phone=phone,
            province_id=province_id,
            district_id=district_id,
            membership_status=MembershipStatus.PROSPECT,
            opt_in_status=False,  # yazışma başlatmak pazarlama rızası değildir
        )
        db.add(member)
        await db.flush()
    elif member.district_id is None and not member.is_deleted:
        province_id, district_id = await resolve_default_region(db)
        if district_id is not None:
            member.province_id, member.district_id = province_id, district_id
            # Açık konuşma bölgesiz kalmasın (aksi halde ilçe sorumluları göremez)
            open_convs = (
                (
                    await db.execute(
                        select(Conversation).where(
                            Conversation.member_id == member.id,
                            Conversation.status != ConversationStatus.RESOLVED,
                            Conversation.district_id.is_(None),
                        )
                    )
                )
                .scalars()
                .all()
            )
            for c in open_convs:
                c.province_id, c.district_id = province_id, district_id
    return member


async def handle_inbound(
    db: AsyncSession, m: dict[str, Any], contacts: dict[str, str | None], summary: ProcessSummary
) -> None:
    wamid = m.get("id")
    if wamid and (await db.execute(select(Message.id).where(Message.wamid == wamid))).first():
        summary.duplicates += 1
        return

    member = await _find_or_create_member(db, m.get("from", ""), contacts.get(m.get("from", "")))
    if member.is_deleted:
        # Unutulma hakkı kullanılmış/silinmiş kayıt: içerik saklanmaz
        summary.duplicates += 1
        return

    ts = _ts(m.get("timestamp"))
    mtype, content, text, reply_id = _parse_inbound(m)
    context_wamid = (m.get("context") or {}).get("id")
    if context_wamid:
        content["context"] = {"id": context_wamid}

    conv = await get_or_open_conversation(db, member)
    msg = Message(
        conversation_id=conv.id,
        member_id=member.id,
        direction=MessageDirection.INBOUND,
        type=mtype,
        content=content,
        wamid=wamid,
        status=MessageStatus.RECEIVED,
        sent_at=ts,
    )
    db.add(msg)
    if member.last_inbound_at is None or ts > member.last_inbound_at:
        member.last_inbound_at = ts
    if conv.last_inbound_at is None or ts > conv.last_inbound_at:
        conv.last_inbound_at = ts
    conv.last_message_at = max(filter(None, [conv.last_message_at, ts]))
    await db.flush()

    if context_wamid:
        recipient = (
            await db.execute(select(CampaignRecipient).where(CampaignRecipient.wamid == context_wamid))
        ).scalar_one_or_none()
        if recipient is not None:
            recipient.replied_at = recipient.replied_at or ts
            if mtype == MessageType.BUTTON_REPLY and reply_id:
                recipient.button_payload = recipient.button_payload or reply_id

    event = InboundEvent(
        member_id=member.id,
        conversation_id=conv.id,
        message_id=msg.id,
        type=mtype,
        text=text,
        reply_id=reply_id,
        context_wamid=context_wamid,
    )
    summary.messages += 1
    summary.events.append(event)
    if mtype in (MessageType.IMAGE, MessageType.VIDEO) and content.get("media_id"):
        summary.media_message_ids.append(msg.id)
    for hook in _inbound_hooks:
        await hook(db, event)
    if event.handled_by_flow:
        # Asistan bu mesajı daha sonra başka mesajlarla birlikte toplamasın
        msg.content = {**msg.content, "handled_by_flow": True}
    elif mtype in ASSISTANT_TYPES and conv.id not in summary.assistant_conversation_ids:
        summary.assistant_conversation_ids.append(conv.id)


async def handle_status(db: AsyncSession, s: dict[str, Any], summary: ProcessSummary) -> None:
    mapped = STATUS_MAP.get(s.get("status", ""))
    wamid = s.get("id")
    if not mapped or not wamid:
        summary.unknown_statuses += 1
        return
    msg_status, rec_status = mapped
    ts = _ts(s.get("timestamp"))
    error = (s.get("errors") or [None])[0]

    msg = (await db.execute(select(Message).where(Message.wamid == wamid))).scalar_one_or_none()
    rec = (await db.execute(select(CampaignRecipient).where(CampaignRecipient.wamid == wamid))).scalar_one_or_none()
    if msg is None and rec is None:
        summary.unknown_statuses += 1
        log.info("Bilinmeyen wamid için durum: %s %s", wamid, s.get("status"))
        return

    if msg is not None:
        _apply(msg, msg_status, ts, error, MESSAGE_RANK, MessageStatus.FAILED, MessageStatus.READ)
    if rec is not None:
        _apply(rec, rec_status, ts, error, RECIPIENT_RANK, RecipientStatus.FAILED, RecipientStatus.READ)
        if error is not None:
            rec.last_error = error
    summary.statuses += 1


def _apply(obj: Any, new: Any, ts: datetime, error: dict | None, rank: dict, failed: Any, read: Any) -> None:
    """Durumu sadece ileri taşır (Meta olayları sırasız gelebilir): read sonrası gelen delivered yok sayılır."""
    if new == failed:
        if obj.status != read:
            obj.status = failed
            if hasattr(obj, "failed_at"):
                obj.failed_at = ts
            if hasattr(obj, "error") and error is not None:
                obj.error = error
        return
    current = rank.get(obj.status, -1)
    if rank[new] > current:
        obj.status = new
    # Zaman damgaları: okundu bilgisi teslim edildiği anlamına da gelir
    if rank[new] >= 1 and obj.sent_at is None:
        obj.sent_at = ts
    if rank[new] >= 2 and obj.delivered_at is None:
        obj.delivered_at = ts
    if rank[new] >= 3 and obj.read_at is None:
        obj.read_at = ts


async def process_payload(db: AsyncSession, payload: dict[str, Any]) -> ProcessSummary:
    summary = ProcessSummary()
    for entry in payload.get("entry", []) or []:
        for change in entry.get("changes", []) or []:
            if change.get("field") != "messages":
                continue
            value = change.get("value", {}) or {}
            contacts = {c.get("wa_id"): (c.get("profile") or {}).get("name") for c in value.get("contacts", []) or []}
            for m in value.get("messages", []) or []:
                await handle_inbound(db, m, contacts, summary)
            for s in value.get("statuses", []) or []:
                await handle_status(db, s, summary)
    return summary
