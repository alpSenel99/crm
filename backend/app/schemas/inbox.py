from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import (
    ConversationStatus,
    FlowRunStatus,
    MessageDirection,
    MessageType,
    TaskStatus,
    VolunteerApplicationStatus,
)
from app.schemas.messaging import MessageOut


class InboxMember(BaseModel):
    id: uuid.UUID
    full_name: str
    phone: str | None
    opt_in_status: bool
    tags: list[str]
    province_name: str | None
    district_name: str | None


class LastMessage(BaseModel):
    direction: MessageDirection
    type: MessageType
    preview: str
    created_at: datetime


class ConversationOut(BaseModel):
    id: uuid.UUID
    member: InboxMember
    status: ConversationStatus
    assigned_user_id: uuid.UUID | None
    assigned_user_name: str | None
    bot_active: bool
    last_inbound_at: datetime | None
    last_message_at: datetime | None
    service_window_open: bool
    service_window_remaining_sec: int
    last_message: LastMessage | None = None


class NoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    author_user_id: uuid.UUID | None
    body: str
    created_at: datetime


class ActiveRunOut(BaseModel):
    id: uuid.UUID
    flow_name: str
    status: FlowRunStatus
    current_node_id: str | None
    context: dict[str, Any]


class ConversationDetail(ConversationOut):
    messages: list[MessageOut]
    notes: list[NoteOut]
    active_run: ActiveRunOut | None


class ReplyIn(BaseModel):
    text: str = Field(min_length=1, max_length=4096)


class AssignIn(BaseModel):
    user_id: uuid.UUID | None = Field(description="null → atamayı kaldır")


class NoteIn(BaseModel):
    body: str = Field(min_length=1, max_length=4000)


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    type: str
    title: str
    body: str | None
    link: str | None
    read_at: datetime | None
    created_at: datetime


class TaskOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    title: str
    description: str | None
    member_id: uuid.UUID | None
    conversation_id: uuid.UUID | None
    province_id: int | None
    district_id: int | None
    assigned_user_id: uuid.UUID | None
    status: TaskStatus
    due_at: datetime | None
    created_at: datetime
    member_name: str | None = None
    assignee_name: str | None = None


class TaskUpdate(BaseModel):
    status: TaskStatus | None = None
    assigned_user_id: uuid.UUID | None = None


class VolunteerApplicationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    member_id: uuid.UUID
    province_id: int | None
    district_id: int | None
    interest: str | None
    requested_task: str | None
    status: VolunteerApplicationStatus
    assigned_user_id: uuid.UUID | None
    created_at: datetime
    member_name: str | None = None
    assignee_name: str | None = None


class VolunteerApplicationUpdate(BaseModel):
    status: VolunteerApplicationStatus | None = None
    assigned_user_id: uuid.UUID | None = None
