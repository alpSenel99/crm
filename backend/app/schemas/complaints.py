from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.complaint import COMPLAINT_CATEGORIES
from app.models.enums import ComplaintStatus, Urgency


def _check_categories(v: list[str] | None) -> list[str] | None:
    if v is None:
        return v
    bad = [c for c in v if c not in COMPLAINT_CATEGORIES]
    if bad:
        raise ValueError(f"Geçersiz kategori: {', '.join(bad)}")
    return list(dict.fromkeys(v))


class AuthorityIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    categories: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool = True
    province_id: int | None = None
    district_id: int | None = None

    _cats = field_validator("categories")(_check_categories)


class AuthorityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    categories: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None
    province_id: int | None = None
    district_id: int | None = None

    _cats = field_validator("categories")(_check_categories)


class AuthorityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    email: str
    categories: list[str]
    notes: str | None
    is_active: bool
    province_id: int | None
    district_id: int | None
    created_at: datetime
    updated_at: datetime


class ComplaintCategoriesOut(BaseModel):
    categories: list[str]


# ------------------------------------------------------------------ şikâyetler
class ComplaintOut(BaseModel):
    """Liste satırı."""

    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    created_at: datetime
    updated_at: datetime
    status: ComplaintStatus
    category: str | None
    neighborhood: str | None
    summary: str
    urgency: Urgency
    needs_review: bool
    review_reason: str | None
    district_id: int | None
    assigned_user_id: uuid.UUID | None
    authority_id: uuid.UUID | None


class EvidenceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    original_filename: str
    mime_type: str
    size_bytes: int


class ComplaintMember(BaseModel):
    id: uuid.UUID
    full_name: str
    phone: str | None


class ComplaintDetail(ComplaintOut):
    member: ComplaintMember
    conversation_id: uuid.UUID | None
    location_text: str | None
    ai_confidence: float | None
    draft_reply: str | None
    email_subject: str | None
    email_body: str | None
    authority_name: str | None = None
    assigned_user_name: str | None = None
    forwarded_at: datetime | None
    resolved_at: datetime | None
    service_window_open: bool
    evidence: list[EvidenceOut] = Field(default_factory=list)
    # İşlem yapıldı ama vatandaşa durum haberi gönderilemediyse dolu döner
    warning: str | None = None


class ComplaintSummaryOut(BaseModel):
    needs_review: int


class ComplaintReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


class ComplaintForwardIn(BaseModel):
    authority_id: uuid.UUID
    subject: str = Field(min_length=1, max_length=300)
    body: str = Field(min_length=1, max_length=20000)
    include_identity: bool = False
    identity_consent_confirmed: bool = False


class ComplaintUpdate(BaseModel):
    status: ComplaintStatus | None = None
    category: str | None = None
    authority_id: uuid.UUID | None = None
    assigned_user_id: uuid.UUID | None = None

    @field_validator("category")
    @classmethod
    def _cat(cls, v: str | None) -> str | None:
        if v is not None and v not in COMPLAINT_CATEGORIES:
            raise ValueError(f"Geçersiz kategori: {v}")
        return v
