"""Giden mesaj servisi: kurallar (rıza, 24 saat penceresi) + gönderim + veritabanı kaydı.

Gerçek ve mock mod aynı yoldan geçer; tek fark istemcidir. Mock modda mesajlar `is_mock=True`
ile kaydedilir ve simülatör ekranında görüntülenir.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, FlowRun, Member, Message, Template
from app.models.enums import (
    ConversationStatus,
    FlowRunStatus,
    MessageDirection,
    MessageStatus,
    MessageType,
    TemplateCategory,
    TemplateStatus,
)
from app.services import audit
from app.services.template_vars import resolve_variables
from app.whatsapp import payloads
from app.whatsapp.client import WhatsAppClient
from app.whatsapp.errors import (
    ConsentRequiredError,
    ServiceWindowClosedError,
    WhatsAppApiError,
    WhatsAppError,
)
from app.whatsapp.template_rules import validate_template

SERVICE_WINDOW = timedelta(hours=24)


def service_window_open(member: Member, now: datetime | None = None) -> bool:
    now = now or datetime.now(UTC)
    return member.last_inbound_at is not None and now - member.last_inbound_at < SERVICE_WINDOW


def service_window_remaining(member: Member, now: datetime | None = None) -> int:
    """Pencerenin kapanmasına kalan saniye (kapalıysa 0)."""
    now = now or datetime.now(UTC)
    if member.last_inbound_at is None:
        return 0
    return max(0, int((member.last_inbound_at + SERVICE_WINDOW - now).total_seconds()))


async def get_or_open_conversation(db: AsyncSession, member: Member) -> Conversation:
    conv = (
        await db.execute(
            select(Conversation).where(
                Conversation.member_id == member.id, Conversation.status != ConversationStatus.RESOLVED
            )
        )
    ).scalar_one_or_none()
    if conv is None:
        conv = Conversation(member_id=member.id, province_id=member.province_id, district_id=member.district_id)
        db.add(conv)
        await db.flush()
    return conv


async def lock_open_conversation(db: AsyncSession, member: Member) -> Conversation | None:
    """Üyenin açık konuşmasını kilitleyerek (taze) okur; yoksa None."""
    return (
        await db.execute(
            select(Conversation)
            .where(Conversation.member_id == member.id, Conversation.status != ConversationStatus.RESOLVED)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()


async def stop_bot(db: AsyncSession, conv: Conversation) -> None:
    """Temsilci devraldığında bot susar; yanıt bekleyen akış oturumu temsilciye devredilmiş sayılır."""
    conv.bot_active = False
    await db.execute(
        update(FlowRun)
        .where(
            FlowRun.conversation_id == conv.id,
            FlowRun.status.in_([FlowRunStatus.RUNNING, FlowRunStatus.WAITING_INPUT]),
        )
        .values(status=FlowRunStatus.HANDED_OFF)
    )


async def staff_takeover(db: AsyncSession, conv: Conversation, user_id: uuid.UUID) -> None:
    """Görevli vatandaşa yazdı: bot (asistan ve akışlar) susar, atanmamış konuşma yazan görevliye atanır."""
    await stop_bot(db, conv)
    if conv.assigned_user_id is None:
        conv.assigned_user_id = user_id
        conv.status = ConversationStatus.ASSIGNED


def _require_phone(member: Member) -> str:
    if member.is_deleted or not member.phone:
        raise WhatsAppError("Bu üyeye mesaj gönderilemez (silinmiş veya telefon numarası yok).")
    return member.phone


async def _dispatch(
    db: AsyncSession,
    client: WhatsAppClient,
    member: Member,
    payload: dict[str, Any],
    *,
    msg_type: MessageType,
    content: dict[str, Any],
    campaign_id: uuid.UUID | None = None,
    flow_run_id: uuid.UUID | None = None,
    sent_by_user_id: uuid.UUID | None = None,
) -> Message:
    """API çağrısını yapar ve sonucu (başarılı/başarısız) mesaj olarak kaydeder. API hatasında istisna
    fırlatmaz; mesajın status=FAILED ve error alanı dolu döner (kampanya motoru tekrar deneme kararı verir)."""
    conv = await get_or_open_conversation(db, member)
    now = datetime.now(UTC)
    msg = Message(
        conversation_id=conv.id,
        member_id=member.id,
        direction=MessageDirection.OUTBOUND,
        type=msg_type,
        content=content,
        campaign_id=campaign_id,
        flow_run_id=flow_run_id,
        sent_by_user_id=sent_by_user_id,
        is_mock=client.is_mock,
    )
    try:
        result = await client.send_message(payload)
    except WhatsAppApiError as e:
        msg.status = MessageStatus.FAILED
        msg.failed_at = now
        msg.error = e.as_dict() | {"retryable": e.retryable}
    else:
        msg.wamid = result.wamid
        msg.status = MessageStatus.SENT
        msg.sent_at = now
    conv.last_message_at = now
    db.add(msg)
    await db.flush()
    return msg


async def send_text(
    db: AsyncSession,
    client: WhatsAppClient,
    member: Member,
    body: str,
    *,
    sent_by_user_id: uuid.UUID | None = None,
    flow_run_id: uuid.UUID | None = None,
) -> Message:
    phone = _require_phone(member)
    if not service_window_open(member):
        raise ServiceWindowClosedError(
            "24 saatlik görüşme penceresi kapalı. Bu üyeye yalnızca onaylı şablon mesajı gönderilebilir."
        )
    payload = payloads.build_text(phone, body)
    return await _dispatch(
        db, client, member, payload, msg_type=MessageType.TEXT, content={"text": body},
        sent_by_user_id=sent_by_user_id, flow_run_id=flow_run_id,
    )  # fmt: skip


async def send_interactive(
    db: AsyncSession,
    client: WhatsAppClient,
    member: Member,
    payload: dict[str, Any],
    *,
    flow_run_id: uuid.UUID | None = None,
) -> Message:
    """Hazır interactive payload (build_reply_buttons / build_list çıktısı) gönderir."""
    _require_phone(member)
    if not service_window_open(member):
        raise ServiceWindowClosedError("24 saatlik görüşme penceresi kapalı; interactive mesaj gönderilemez.")
    itype = payload.get("interactive", {}).get("type")
    msg_type = MessageType.INTERACTIVE_LIST if itype == "list" else MessageType.INTERACTIVE_BUTTONS
    return await _dispatch(
        db, client, member, payload, msg_type=msg_type, content={"interactive": payload["interactive"]},
        flow_run_id=flow_run_id,
    )  # fmt: skip


def template_definition(t: Template) -> dict[str, Any]:
    return {
        "name": t.name,
        "language": t.language,
        "category": t.category.value,
        "parameter_format": t.parameter_format.value,
        "components": t.components,
    }


def build_template_payload_for_member(
    template: Template,
    member: Member,
    *,
    values: dict[str, Any] | None = None,
    header_media: dict[str, Any] | None = None,
    button_params: dict[int, str] | None = None,
    cards: list[dict[str, Any]] | None = None,
) -> tuple[dict[str, Any], dict[str, str]]:
    definition = template_definition(template)
    variables = validate_template(definition).variables
    resolved = resolve_variables(template.variable_mapping or {}, variables, member, values)
    payload = payloads.build_template(
        member.phone or "", definition, values=resolved, header_media=header_media,
        button_params=button_params, cards=cards,
    )  # fmt: skip
    return payload, resolved


async def send_template(
    db: AsyncSession,
    client: WhatsAppClient,
    member: Member,
    template: Template,
    *,
    values: dict[str, Any] | None = None,
    header_media: dict[str, Any] | None = None,
    button_params: dict[int, str] | None = None,
    cards: list[dict[str, Any]] | None = None,
    campaign_id: uuid.UUID | None = None,
    flow_run_id: uuid.UUID | None = None,
    sent_by_user_id: uuid.UUID | None = None,
    transactional: bool = False,
    actor: Any | None = None,
) -> Message:
    """Şablon mesajı gönderir.

    `transactional=True`: vatandaşın kendi başvurusuyla ilgili işlem bildirimi (ör. şikâyet durumu).
    Yalnızca UTILITY şablonlarda opt-in kapısı atlanır; gönderim denetim kaydına
    `reason="complaint_status"` ile yazılır.
    """
    _require_phone(member)
    if transactional:
        if template.category != TemplateCategory.UTILITY:
            raise WhatsAppError(f"'{template.name}' şablonu UTILITY kategorisinde değil; rıza kapısı atlanamaz.")
    # KVKK kapısı (savunma derinliği): rızası olmayan üyeye işletme başlatmalı mesaj gönderilmez.
    elif not member.opt_in_status:
        raise ConsentRequiredError("Üyenin WhatsApp bilgilendirme rızası (opt-in) bulunmuyor.")
    if template.status != TemplateStatus.APPROVED:
        raise WhatsAppError(f"'{template.name}' şablonu onaylı değil (durum: {template.status.value}).")
    payload, resolved = build_template_payload_for_member(
        template, member, values=values, header_media=header_media, button_params=button_params, cards=cards
    )
    content = {
        "template": template.name,
        "template_id": str(template.id),
        "variables": resolved,
        "preview": payloads.render_template_preview(template_definition(template), resolved),
        "payload": payload["template"],
    }
    msg = await _dispatch(
        db, client, member, payload, msg_type=MessageType.TEMPLATE, content=content,
        campaign_id=campaign_id, flow_run_id=flow_run_id, sent_by_user_id=sent_by_user_id,
    )  # fmt: skip
    if transactional:
        await audit.log(
            db,
            actor=actor,
            action="message.transactional_template",
            entity_type="message",
            entity_id=msg.id,
            province_id=member.province_id,
            district_id=member.district_id,
            after={
                "reason": "complaint_status",
                "template": template.name,
                "member_id": str(member.id),
                "opt_in_status": member.opt_in_status,
                "status": msg.status.value,
            },
        )
    return msg
