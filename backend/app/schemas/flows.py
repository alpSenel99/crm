from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.models.enums import FlowRunStatus


class TriggerConfig(BaseModel):
    keywords: list[str] = Field(default_factory=list)
    match: Literal["exact_normalized", "contains_normalized"] = "exact_normalized"
    button_payloads: list[str] = Field(default_factory=list)
    template_names: list[str] = Field(default_factory=list)


class FlowIn(BaseModel):
    key: str | None = Field(default=None, pattern=r"^[a-z0-9_]{3,64}$", description="Boşsa addan üretilir")
    name: str = Field(min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    priority: int = Field(default=100, ge=1, le=1000)
    trigger_config: TriggerConfig
    draft_graph: dict[str, Any]


class FlowUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    priority: int | None = Field(default=None, ge=0, le=1000)
    trigger_config: TriggerConfig | None = None
    draft_graph: dict[str, Any] | None = None


class FlowOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    key: str
    name: str
    description: str | None
    is_active: bool
    is_system: bool
    priority: int
    trigger_config: dict[str, Any]
    draft_graph: dict[str, Any]
    published_graph: dict[str, Any] | None
    published_version: int
    updated_at: datetime
    has_unpublished_changes: bool = False


class GraphCheckOut(BaseModel):
    ok: bool
    errors: list[str]
    warnings: list[str]


class FlowRunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    flow_id: uuid.UUID
    flow_version: int
    member_id: uuid.UUID
    conversation_id: uuid.UUID | None
    current_node_id: str | None
    context: dict[str, Any]
    status: FlowRunStatus
    created_at: datetime
    updated_at: datetime
    expires_at: datetime | None
