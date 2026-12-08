from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    MessageDirection,
    MessageStatus,
    MessageType,
    ParameterFormat,
    TemplateCategory,
    TemplateKind,
    TemplateStatus,
)


class MessageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    conversation_id: uuid.UUID
    member_id: uuid.UUID
    direction: MessageDirection
    type: MessageType
    content: dict[str, Any]
    wamid: str | None
    status: MessageStatus
    sent_at: datetime | None
    delivered_at: datetime | None
    read_at: datetime | None
    failed_at: datetime | None
    error: dict[str, Any] | None
    campaign_id: uuid.UUID | None
    is_mock: bool
    created_at: datetime


class SendTextRequest(BaseModel):
    member_id: uuid.UUID
    text: str = Field(min_length=1, max_length=4096)


class CardInput(BaseModel):
    media_id: str | None = Field(default=None, description="Meta media_id veya yüklenen medya kaydının id'si")
    values: dict[str, str] = Field(default_factory=dict)
    button_params: dict[int, str] = Field(default_factory=dict)


class SendTemplateRequest(BaseModel):
    member_id: uuid.UUID
    template_id: uuid.UUID
    values: dict[str, str] = Field(default_factory=dict, description="Kampanya/sabit değişken değerleri")
    header_media_id: str | None = None
    button_params: dict[int, str] = Field(default_factory=dict)
    cards: list[CardInput] = Field(default_factory=list)


class TemplateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    category: TemplateCategory
    language: str
    parameter_format: ParameterFormat
    kind: TemplateKind
    status: TemplateStatus
    components: list[dict[str, Any]]
    variable_mapping: dict[str, Any]
    meta_template_id: str | None
    rejection_reason: str | None
    updated_at: datetime


class TemplateIn(BaseModel):
    name: str = Field(min_length=1, max_length=512)
    category: TemplateCategory
    language: str = "tr"
    parameter_format: ParameterFormat = ParameterFormat.NAMED
    components: list[dict[str, Any]]
    variable_mapping: dict[str, str] = Field(default_factory=dict)


class TemplateCheckOut(BaseModel):
    ok: bool
    kind: str
    variables: list[str]
    errors: list[str]
    warnings: list[str]


class TemplatePreviewRequest(BaseModel):
    member_id: uuid.UUID | None = None
    values: dict[str, str] = Field(default_factory=dict)
    header_media_id: str | None = None
    button_params: dict[int, str] = Field(default_factory=dict)
    cards: list[CardInput] = Field(default_factory=list)


class TemplatePreviewOut(BaseModel):
    preview: dict[str, Any]
    payload: dict[str, Any] | None
    errors: list[str]


class MediaOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    original_filename: str
    mime_type: str
    size_bytes: int
    width: int | None
    height: int | None
    meta_media_id: str | None
    meta_header_handle: str | None
    created_at: datetime


class MediaUploadOut(BaseModel):
    media: MediaOut
    warnings: list[str]


class SimInboundRequest(BaseModel):
    member_id: uuid.UUID | None = None
    phone: str | None = Field(default=None, description="Kayıtlı olmayan bir numarayı simüle etmek için")
    kind: Literal["text", "button_reply", "list_reply", "template_button"] = "text"
    text: str | None = Field(default=None, max_length=4096)
    reply_id: str | None = None
    reply_title: str | None = None
    context_wamid: str | None = Field(default=None, description="Yanıt verilen giden mesajın wamid'i")
    profile_name: str = "Simülasyon Kullanıcısı"


class SimStatusRequest(BaseModel):
    wamid: str
    status: Literal["sent", "delivered", "read", "failed"] = "read"
    lifecycle: bool = Field(default=False, description="true ise sent→delivered→read (veya failed) sırayla gönderilir")


class SimResult(BaseModel):
    webhook_responses: list[dict[str, Any]]
    payloads: list[dict[str, Any]]


class SimConversationOut(BaseModel):
    member_id: uuid.UUID
    full_name: str
    phone: str | None
    opt_in_status: bool
    service_window_open: bool
    service_window_remaining_sec: int
    messages: list[MessageOut]
