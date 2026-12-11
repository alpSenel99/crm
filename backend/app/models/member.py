from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    Text,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, CreatedAt, Timestamps, UUIDPk
from app.models.enums import (
    AttendanceStatus,
    ConsentAction,
    ImportJobStatus,
    MembershipStatus,
    VolunteerApplicationStatus,
    pg_enum,
)
from app.models.region import District, Province


class Member(UUIDPk, Timestamps, Base):
    __tablename__ = "members"
    __table_args__ = (
        # Anonimleştirilen üyelerde phone NULL olur; benzersizlik sadece dolu numaralar için
        Index("uq_members_phone", "phone", unique=True, postgresql_where=text("phone IS NOT NULL")),
        Index("ix_members_region", "province_id", "district_id"),
        Index("ix_members_opt_in_active", "opt_in_status", postgresql_where=text("NOT is_deleted")),
        Index("ix_members_tags", "tags", postgresql_using="gin"),
        Index("ix_members_interests", "interests", postgresql_using="gin"),
        Index(
            "ix_members_search_key_trgm",
            "search_key",
            postgresql_using="gin",
            postgresql_ops={"search_key": "gin_trgm_ops"},
        ),
    )

    full_name: Mapped[str] = mapped_column(Text)
    search_key: Mapped[str] = mapped_column(Text, default="", server_default="")
    phone: Mapped[str | None] = mapped_column(Text)
    province_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("provinces.id", ondelete="RESTRICT"))
    district_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("districts.id", ondelete="RESTRICT"))
    neighborhood: Mapped[str | None] = mapped_column(Text, index=True)
    membership_status: Mapped[MembershipStatus] = mapped_column(
        pg_enum(MembershipStatus, "membership_status"),
        default=MembershipStatus.ACTIVE,
        server_default=MembershipStatus.ACTIVE.value,
    )
    membership_no: Mapped[str | None] = mapped_column(Text, unique=True)
    membership_date: Mapped[date | None] = mapped_column(Date)
    role_title: Mapped[str | None] = mapped_column(Text)
    interests: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    language: Mapped[str] = mapped_column(Text, default="tr", server_default="tr")

    opt_in_status: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    opt_in_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opt_out_timestamp: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    opt_in_source: Mapped[str | None] = mapped_column(Text)

    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    is_deleted: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    anonymized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )

    province: Mapped[Province | None] = relationship(lazy="joined")
    district: Mapped[District | None] = relationship(lazy="joined")


class ConsentEvent(UUIDPk, CreatedAt, Base):
    """Rıza ispat günlüğü — append-only (DB trigger'ı UPDATE/DELETE'i reddeder)."""

    __tablename__ = "consent_events"

    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="RESTRICT"), index=True
    )
    action: Mapped[ConsentAction] = mapped_column(pg_enum(ConsentAction, "consent_action"))
    source: Mapped[str] = mapped_column(Text)
    evidence: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")


class Segment(UUIDPk, Timestamps, Base):
    __tablename__ = "segments"

    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    filters: Mapped[dict[str, Any]] = mapped_column(JSONB, default=dict, server_default="{}")
    province_id: Mapped[int | None] = mapped_column(
        SmallInteger, ForeignKey("provinces.id", ondelete="RESTRICT"), index=True
    )
    district_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("districts.id", ondelete="RESTRICT"), index=True
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class Event(UUIDPk, Timestamps, Base):
    __tablename__ = "events"

    name: Mapped[str] = mapped_column(Text)
    province_id: Mapped[int | None] = mapped_column(
        SmallInteger, ForeignKey("provinces.id", ondelete="RESTRICT"), index=True
    )
    district_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("districts.id", ondelete="RESTRICT"), index=True
    )
    starts_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    location: Mapped[str | None] = mapped_column(Text)
    agenda: Mapped[str | None] = mapped_column(Text)
    contact_person: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )


class EventAttendance(Base):
    __tablename__ = "event_attendances"

    event_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("events.id", ondelete="CASCADE"), primary_key=True
    )
    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    status: Mapped[AttendanceStatus] = mapped_column(pg_enum(AttendanceStatus, "attendance_status"))
    source: Mapped[str | None] = mapped_column(Text)
    responded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=text("now()"))


class VolunteerApplication(UUIDPk, Timestamps, Base):
    __tablename__ = "volunteer_applications"

    member_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("members.id", ondelete="CASCADE"), index=True
    )
    province_id: Mapped[int | None] = mapped_column(
        SmallInteger, ForeignKey("provinces.id", ondelete="RESTRICT"), index=True
    )
    district_id: Mapped[int | None] = mapped_column(
        Integer, ForeignKey("districts.id", ondelete="RESTRICT"), index=True
    )
    interest: Mapped[str | None] = mapped_column(Text)
    requested_task: Mapped[str | None] = mapped_column(Text)
    status: Mapped[VolunteerApplicationStatus] = mapped_column(
        pg_enum(VolunteerApplicationStatus, "volunteer_application_status"),
        default=VolunteerApplicationStatus.NEW,
        server_default=VolunteerApplicationStatus.NEW.value,
    )
    assigned_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), index=True
    )


class ImportJob(UUIDPk, CreatedAt, Base):
    __tablename__ = "import_jobs"

    filename: Mapped[str] = mapped_column(Text)
    status: Mapped[ImportJobStatus] = mapped_column(
        pg_enum(ImportJobStatus, "import_job_status"),
        default=ImportJobStatus.PENDING,
        server_default=ImportJobStatus.PENDING.value,
    )
    total_rows: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    inserted: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    updated: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    duplicates: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    failed: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    error_rows: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, default=list, server_default="[]")
    province_id: Mapped[int | None] = mapped_column(SmallInteger, ForeignKey("provinces.id"))
    district_id: Mapped[int | None] = mapped_column(Integer, ForeignKey("districts.id"))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL")
    )
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
