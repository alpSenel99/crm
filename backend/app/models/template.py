from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, Timestamps, UUIDPk
from app.models.enums import (
    ParameterFormat,
    TemplateCategory,
    TemplateKind,
    TemplateStatus,
    pg_enum,
)


class MediaAsset(UUIDPk, CreatedAt, Base):
    __tablename__ = "media_assets"

    original_filename: Mapped[str] = mapped_column(Text)
    mime_type: Mapped[str] = mapped_column(Text)
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    width: Mapped[int | None] = mapped_column(Integer)
    height: Mapped[int | None] = mapped_column(Integer)
    duration_sec: Mapped[float | None] = mapped_column(Numeric(10, 2))
    sha256: Mapped[str] = mapped_column(Text, index=True)
    # staff: personelin yüklediği (şablon/kampanya kitaplığı); inbound: vatandaşın WhatsApp'tan gönderdiği
    source: Mapped[str] = mapped_column(Text, default="staff", server_default="staff")
    storage_path: Mapped[str] = mapped_column(Text)
    meta_media_id: Mapped[str | None] = mapped_column(Text)
    meta_media_uploaded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    meta_header_handle: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class Template(UUIDPk, Timestamps, Base):
    __tablename__ = "templates"
    __table_args__ = (
        UniqueConstraint("name", "language", name="uq_templates_name_language"),
        CheckConstraint("kind <> 'CAROUSEL' OR category = 'MARKETING'", name="carousel_marketing_only"),
        CheckConstraint("name ~ '^[a-z0-9_]+$'", name="name_snake_case"),
    )

    name: Mapped[str] = mapped_column(Text)
    category: Mapped[TemplateCategory] = mapped_column(pg_enum(TemplateCategory, "template_category"))
    language: Mapped[str] = mapped_column(Text, default="tr", server_default="tr")
    parameter_format: Mapped[ParameterFormat] = mapped_column(
        pg_enum(ParameterFormat, "parameter_format"),
        default=ParameterFormat.NAMED,
        server_default=ParameterFormat.NAMED.value,
    )
    kind: Mapped[TemplateKind] = mapped_column(pg_enum(TemplateKind, "template_kind"))
    status: Mapped[TemplateStatus] = mapped_column(
        pg_enum(TemplateStatus, "template_status"),
        default=TemplateStatus.DRAFT,
        server_default=TemplateStatus.DRAFT.value,
        index=True,
    )
    components: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    variable_mapping: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    meta_template_id: Mapped[str | None] = mapped_column(Text)
    rejection_reason: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
