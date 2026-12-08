from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.core.config import get_settings
from app.models.enums import CampaignStatus, RecipientStatus
from app.schemas.members import MemberFilter
from app.schemas.messaging import CardInput


def _default_rate() -> int:
    return get_settings().campaign_default_rate_per_sec


class CampaignIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    template_id: uuid.UUID
    segment_id: uuid.UUID | None = Field(default=None, description="Kayıtlı segment; verilirse filtreleri kopyalanır")
    filters: MemberFilter | None = Field(default=None, description="Segment yerine doğrudan filtre")
    variable_values: dict[str, str] = Field(default_factory=dict, description="Sabit/kampanya değişken değerleri")
    header_media_id: str | None = None
    button_params: dict[int, str] = Field(default_factory=dict)
    cards: list[CardInput] = Field(default_factory=list)
    event_id: uuid.UUID | None = Field(default=None, description="Davet yanıtları bu etkinliğe katılım olarak yazılır")
    scheduled_at: datetime | None = None
    rate_limit_per_sec: int = Field(default_factory=_default_rate, ge=1, le=80)


class CampaignOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    template_id: uuid.UUID
    segment_id: uuid.UUID | None
    segment_filters_snapshot: dict[str, Any]
    variable_values: dict[str, Any]
    media_overrides: dict[str, Any]
    event_id: uuid.UUID | None
    status: CampaignStatus
    scheduled_at: datetime | None
    started_at: datetime | None
    completed_at: datetime | None
    rate_limit_per_sec: int
    province_id: int | None
    district_id: int | None
    error: str | None
    created_by: uuid.UUID | None
    created_at: datetime


class AudienceOut(BaseModel):
    total: int
    eligible: int
    no_consent: int
    invalid: int
    errors: list[str]
    preview: dict[str, Any] | None = None


class RecipientOut(BaseModel):
    id: uuid.UUID
    member_id: uuid.UUID
    member_name: str | None
    status: RecipientStatus
    attempts: int
    wamid: str | None
    sent_at: datetime | None
    delivered_at: datetime | None
    read_at: datetime | None
    replied_at: datetime | None
    button_payload: str | None
    last_error: dict[str, Any] | None
