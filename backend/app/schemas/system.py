from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel


class ConfigItem(BaseModel):
    key: str
    label: str
    required: bool
    set: bool


class PhoneCheck(BaseModel):
    ok: bool
    error: str | None = None
    display_phone_number: str | None = None
    verified_name: str | None = None
    quality_rating: str | None = None


class AccountCheck(BaseModel):
    ok: bool
    error: str | None = None
    name: str | None = None


class TunnelCheck(BaseModel):
    configured: bool
    running: bool
    public_url: str | None = None
    webhook_url: str | None = None


class WebhookActivity(BaseModel):
    last_received_at: datetime | None
    received_24h: int


class WhatsAppStatusOut(BaseModel):
    mode: Literal["mock", "live"]
    api_version: str
    config: list[ConfigItem]
    phone: PhoneCheck | None
    account: AccountCheck | None
    tunnel: TunnelCheck
    webhook_path: str
    webhook: WebhookActivity
    checked_at: datetime


class HealthCheckOut(BaseModel):
    key: str
    label: str
    state: Literal["ok", "warn", "error"]
    detail: str


class HealthOut(BaseModel):
    checks: list[HealthCheckOut]
    monitoring: bool
    checked_at: datetime
