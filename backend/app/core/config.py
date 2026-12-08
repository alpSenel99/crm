from __future__ import annotations

import base64
import hashlib
from functools import lru_cache
from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=("../.env", ".env"), env_file_encoding="utf-8", extra="ignore")

    app_env: Literal["development", "test", "production"] = "development"
    app_name: str = "Parti CRM"

    secret_key: str = Field(min_length=32)
    field_encryption_key: str | None = None

    database_url: str = "postgresql+asyncpg://crm:crm@localhost:5432/crm"
    test_database_url: str | None = None
    redis_url: str = "redis://localhost:6379/0"

    access_token_ttl_min: int = 15
    refresh_token_ttl_days: int = 7
    login_max_failed: int = 5
    login_lock_minutes: int = 15
    require_2fa_for_super_admin: bool = False
    cors_origins: str = "http://localhost:3000"
    refresh_cookie_name: str = "crm_refresh"

    whatsapp_mock_mode: bool = True
    whatsapp_api_version: str = "v23.0"
    whatsapp_phone_number_id: str | None = None
    whatsapp_business_account_id: str | None = None
    whatsapp_access_token: str | None = None
    whatsapp_app_secret: str | None = None
    whatsapp_verify_token: str | None = None
    campaign_default_rate_per_sec: int = 20

    seed_admin_email: str = "admin@example.org"
    seed_admin_password: str | None = None
    seed_demo_data: bool = True

    @field_validator("field_encryption_key", "seed_admin_password", mode="before")
    @classmethod
    def _empty_to_none(cls, v: str | None) -> str | None:
        return v or None

    @model_validator(mode="after")
    def _production_guards(self) -> Settings:
        if self.app_env == "production":
            weak = ("degistirin", "changeme", "secret")
            if any(w in self.secret_key.lower() for w in weak):
                raise ValueError("Production ortamında zayıf/örnek SECRET_KEY kullanılamaz.")
            if not self.field_encryption_key:
                raise ValueError("Production ortamında FIELD_ENCRYPTION_KEY zorunludur.")
            if not self.whatsapp_mock_mode and not (
                self.whatsapp_app_secret and self.whatsapp_verify_token and self.whatsapp_access_token
            ):
                raise ValueError("Gerçek modda WhatsApp anahtarları (.env) zorunludur.")
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env == "production"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def fernet_key(self) -> bytes:
        if self.field_encryption_key:
            return self.field_encryption_key.encode()
        # Sadece development/test: SECRET_KEY'den deterministik türetme
        digest = hashlib.sha256(("fernet:" + self.secret_key).encode()).digest()
        return base64.urlsafe_b64encode(digest)


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
