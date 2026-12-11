from __future__ import annotations

import uuid
from datetime import date, datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.models.enums import AttendanceStatus, ImportJobStatus, MembershipStatus


def _clean_list(values: list[str] | None) -> list[str]:
    out: list[str] = []
    for v in values or []:
        v = (v or "").strip()
        if v and v not in out:
            out.append(v)
    return out


class MemberFilter(BaseModel):
    """Segment DSL'i: kayıtlı segmentlerde JSON olarak saklanır, üye listesinde sorgu parametresi olarak kullanılır.

    Aynı alan içindeki değerler VEYA, farklı alanlar VE ile birleşir.
    """

    q: str | None = Field(default=None, max_length=100, description="Ad veya telefon içinde arama")
    province_ids: list[int] = Field(default_factory=list)
    district_ids: list[int] = Field(default_factory=list)
    neighborhoods_any: list[str] = Field(default_factory=list, description="Bu mahallelerden biri")
    tags_any: list[str] = Field(default_factory=list, description="Bu etiketlerden en az biri")
    tags_all: list[str] = Field(default_factory=list, description="Bu etiketlerin hepsi")
    tags_none: list[str] = Field(default_factory=list, description="Bu etiketlerden hiçbiri")
    interests_any: list[str] = Field(default_factory=list)
    role_titles: list[str] = Field(default_factory=list)
    membership_statuses: list[MembershipStatus] = Field(default_factory=list)
    opt_in: bool | None = None
    attended_event_ids: list[uuid.UUID] = Field(default_factory=list)
    attendance_statuses: list[AttendanceStatus] = Field(default_factory=list)
    membership_date_from: date | None = None
    membership_date_to: date | None = None

    @field_validator("tags_any", "tags_all", "tags_none", "interests_any", "role_titles", "neighborhoods_any")
    @classmethod
    def _strip(cls, v: list[str]) -> list[str]:
        return _clean_list(v)


class MemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    full_name: str
    phone: str | None
    province_id: int | None
    district_id: int | None
    province_name: str | None = None
    district_name: str | None = None
    neighborhood: str | None = None
    membership_status: MembershipStatus
    membership_no: str | None
    membership_date: date | None
    role_title: str | None
    interests: list[str]
    tags: list[str]
    language: str
    opt_in_status: bool
    opt_in_timestamp: datetime | None
    opt_out_timestamp: datetime | None
    opt_in_source: str | None
    last_inbound_at: datetime | None
    is_deleted: bool
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_member(cls, m: Any) -> MemberOut:
        out = cls.model_validate(m)
        out.province_name = m.province.name if m.province else None
        out.district_name = m.district.name if m.district else None
        return out


class MemberCreate(BaseModel):
    full_name: str = Field(min_length=2, max_length=200)
    phone: str = Field(min_length=7, max_length=30)
    province_id: int | None = None
    district_id: int | None = None
    neighborhood: str | None = Field(default=None, max_length=100)
    membership_status: MembershipStatus = MembershipStatus.ACTIVE
    membership_no: str | None = Field(default=None, max_length=50)
    membership_date: date | None = None
    role_title: str | None = Field(default=None, max_length=100)
    interests: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)
    language: str = Field(default="tr", max_length=10)
    opt_in_status: bool = False
    consent_note: str | None = Field(
        default=None, max_length=500, description="Rıza nasıl alındı? (opt_in_status=true ise zorunlu)"
    )

    @field_validator("interests", "tags")
    @classmethod
    def _lists(cls, v: list[str]) -> list[str]:
        return _clean_list(v)

    @field_validator("neighborhood")
    @classmethod
    def _neighborhood(cls, v: str | None) -> str | None:
        return (v or "").strip() or None


class MemberUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=200)
    phone: str | None = Field(default=None, min_length=7, max_length=30)
    province_id: int | None = None
    district_id: int | None = None
    neighborhood: str | None = Field(default=None, max_length=100)
    membership_status: MembershipStatus | None = None
    membership_no: str | None = Field(default=None, max_length=50)
    membership_date: date | None = None
    role_title: str | None = Field(default=None, max_length=100)
    interests: list[str] | None = None
    tags: list[str] | None = None
    language: str | None = Field(default=None, max_length=10)

    @field_validator("interests", "tags")
    @classmethod
    def _lists(cls, v: list[str] | None) -> list[str] | None:
        return None if v is None else _clean_list(v)

    @field_validator("neighborhood")
    @classmethod
    def _neighborhood(cls, v: str | None) -> str | None:
        return (v or "").strip() or None


class ConsentChange(BaseModel):
    opt_in: bool
    note: str = Field(min_length=3, max_length=500, description="Rıza değişikliğinin dayanağı (ör. yazılı form no)")


class TagsChange(BaseModel):
    add: list[str] = Field(default_factory=list)
    remove: list[str] = Field(default_factory=list)


class SegmentIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    filters: MemberFilter


class SegmentOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    description: str | None
    filters: dict[str, Any]
    province_id: int | None
    district_id: int | None
    created_at: datetime
    updated_at: datetime


class SegmentPreview(BaseModel):
    total: int
    opted_in: int
    sample: list[MemberOut]


class ImportJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    filename: str
    status: ImportJobStatus
    total_rows: int
    inserted: int
    updated: int
    duplicates: int
    failed: int
    error_rows: list[dict[str, Any]]
    created_at: datetime
    finished_at: datetime | None
