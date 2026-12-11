"""Vatandaş şikâyetleri ve şikâyetlerin iletileceği merciiler."""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Index, Integer, SmallInteger, Text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Timestamps, UUIDPk
from app.models.enums import ComplaintStatus, Urgency, pg_enum

# Başlangıç kategori listesi; panelden düzenleme kapsam dışıdır.
COMPLAINT_CATEGORIES: tuple[str, ...] = (
    "Yol ve kaldırım",
    "Temizlik ve çöp",
    "Park ve yeşil alan",
    "Su ve kanalizasyon",
    "Elektrik ve aydınlatma",
    "Ulaşım",
    "Gürültü",
    "Güvenlik",
    "Sosyal yardım",
    "Diğer",
)


class Authority(UUIDPk, Timestamps, Base):
    """Şikâyetin iletilebileceği mercii (belediye birimi vb.). İl/ilçe boşsa her yerde geçerlidir."""

    __tablename__ = "authorities"

    name: Mapped[str] = mapped_column(Text)
    email: Mapped[str] = mapped_column(Text)
    categories: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    notes: Mapped[str | None] = mapped_column(Text)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, server_default="true")
    province_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("provinces.id"), index=True)
    district_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("districts.id"), index=True)


class Complaint(UUIDPk, Timestamps, Base):
    __tablename__ = "complaints"
    __table_args__ = (Index("ix_complaints_region", "province_id", "district_id"),)

    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="CASCADE"), index=True
    )
    conversation_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversations.id", ondelete="SET NULL"), index=True
    )
    province_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("provinces.id"))
    district_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("districts.id"))

    category: Mapped[str | None] = mapped_column(Text)
    neighborhood: Mapped[str | None] = mapped_column(Text)
    location_text: Mapped[str | None] = mapped_column(Text)
    urgency: Mapped[Urgency] = mapped_column(
        pg_enum(Urgency, "urgency"), default=Urgency.NORMAL, server_default=Urgency.NORMAL.value
    )
    summary: Mapped[str] = mapped_column(Text)

    status: Mapped[ComplaintStatus] = mapped_column(
        pg_enum(ComplaintStatus, "complaint_status"),
        default=ComplaintStatus.NEW,
        server_default=ComplaintStatus.NEW.value,
        index=True,
    )
    needs_review: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    review_reason: Mapped[str | None] = mapped_column(Text)

    authority_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("authorities.id", ondelete="SET NULL"), index=True
    )

    draft_reply: Mapped[str | None] = mapped_column(Text)
    email_subject: Mapped[str | None] = mapped_column(Text)
    email_body: Mapped[str | None] = mapped_column(Text)

    evidence_asset_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), default=list, server_default="{}"
    )
    message_ids: Mapped[list[uuid.UUID]] = mapped_column(ARRAY(UUID(as_uuid=True)), default=list, server_default="{}")

    ai_confidence: Mapped[float | None] = mapped_column(Float)
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )

    forwarded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
