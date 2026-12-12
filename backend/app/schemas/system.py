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


class AiStatusOut(BaseModel):
    provider: Literal["mock", "anthropic"]  # .env'deki AI_PROVIDER
    active: Literal["mock", "anthropic"]  # fiilen kullanılan; anahtar yoksa sahte
    key_set: bool  # anahtarın kendisi hiçbir zaman dönmez
    model: str
    month_spend_usd: float
    monthly_budget_usd: float
    auto_reply: bool
    real_line: bool
    checked_at: datetime


class AiTestOut(BaseModel):
    ok: bool
    message: str


class HealthCheckOut(BaseModel):
    key: str
    label: str
    state: Literal["ok", "warn", "error"]
    detail: str


class HealthOut(BaseModel):
    checks: list[HealthCheckOut]
    monitoring: bool
    checked_at: datetime
