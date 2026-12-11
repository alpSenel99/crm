from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, Timestamps, UUIDPk
from app.models.enums import (
    ConversationStatus,
    MessageDirection,
    MessageStatus,
    MessageType,
    pg_enum,
)


class Conversation(UUIDPk, Timestamps, Base):
    __tablename__ = "conversations"
    __table_args__ = (
        # Bir üyenin aynı anda tek açık (çözülmemiş) konuşması olabilir
        Index(
            "uq_conversations_member_open",
            "member_id",
            unique=True,
            postgresql_where=text("status <> 'RESOLVED'"),
        ),
        Index("ix_conversations_region", "province_id", "district_id"),
    )

    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="CASCADE"), index=True
    )
    province_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("provinces.id"))
    district_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("districts.id"))
    status: Mapped[ConversationStatus] = mapped_column(
        pg_enum(ConversationStatus, "conversation_status"),
        default=ConversationStatus.OPEN,
        server_default=ConversationStatus.OPEN.value,
        index=True,
    )
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )
    bot_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    # Yapay zekâ asistanının tanıtım cümlesinin gönderildiği an (bir kez gönderilir)
    assistant_intro_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Message(UUIDPk, CreatedAt, Base):
    __tablename__ = "messages"
    __table_args__ = (Index("ix_messages_conversation_created", "conversation_id", "created_at"),)

    # now() işlem başlangıcıdır; aynı işlemdeki gelen mesaj + bot yanıtı doğru sıralansın diye gerçek saat
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=text("clock_timestamp()"), nullable=False
    )

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE")
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="CASCADE"), index=True
    )
    direction: Mapped[MessageDirection] = mapped_column(pg_enum(MessageDirection, "message_direction"))
    type: Mapped[MessageType] = mapped_column(pg_enum(MessageType, "message_type"))
    content: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    wamid: Mapped[str | None] = mapped_column(Text, unique=True)
    status: Mapped[MessageStatus] = mapped_column(
        pg_enum(MessageStatus, "message_status"),
        default=MessageStatus.PENDING,
        server_default=MessageStatus.PENDING.value,
    )
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    campaign_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("campaigns.id", ondelete="SET NULL"), index=True
    )
    flow_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("flow_runs.id", ondelete="SET NULL")
    )
    sent_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    is_mock: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")


class InternalNote(UUIDPk, CreatedAt, Base):
    __tablename__ = "internal_notes"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    author_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text)


class WebhookEvent(UUIDPk, Base):
    __tablename__ = "webhook_events"

    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))
    signature_valid: Mapped[bool] = mapped_column(Boolean)
    event_key: Mapped[str | None] = mapped_column(Text, unique=True)  # idempotency
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB)
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
