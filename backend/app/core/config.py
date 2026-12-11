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
    whatsapp_app_id: str | None = None  # şablon header örneği için resumable upload
    whatsapp_graph_base_url: str = "https://graph.facebook.com"
    # Geliştirmede Meta testi için açılan cloudflared tünelinin metrik adresi (docker compose ayarlar)
    tunnel_metrics_url: str | None = None
    # Bu numaraya yazan bölgesiz kişilerin düşeceği bölge, "İl/İlçe" biçiminde (örn. "İstanbul/Bakırköy"); boşsa kapalı
    whatsapp_default_district: str | None = None
    whatsapp_http_timeout_sec: float = 15.0
    whatsapp_max_retries: int = 3
    # Mock modda bu son eke sahip numaralara gönderim "başarısız" simüle edilir (hata akışı testi için)
    whatsapp_mock_fail_suffix: str = "9999"
    campaign_default_rate_per_sec: int = 20
    # Meta'nın numara başına gönderim hızı (varsayılan katman ~80 mesaj/sn); tüm kampanyalar toplamı
    whatsapp_global_rate_per_sec: int = 80
    campaign_max_attempts: int = 3
    campaign_retry_base_sec: int = 30
    campaign_batch_size: int = 50
    flow_run_ttl_hours: int = 24
    flow_max_steps: int = 30

    media_root: str = "media"
    # Yedek servisinin son başarılı yedek zamanını yazdığı dosya (canlıda /backups/son-basarili-yedek)
    backup_status_file: str | None = None
    backup_interval_hours: int = 24
    # Hata izleme (Sentry ya da GlitchTip); boşsa kapalı
    sentry_dsn: str | None = None
    import_max_bytes: int = 10 * 1024 * 1024
    import_max_rows: int = 50_000

    # Yapay zekâ: "mock" hiçbir dış isteğe çıkmaz; "anthropic" Claude API'yi kullanır (ANTHROPIC_API_KEY zorunlu)
    ai_provider: Literal["mock", "anthropic"] = "mock"
    anthropic_api_key: str | None = None
    ai_model: str = "claude-sonnet-5-5"
    # Aylık harcama sınırı (ABD doları, İstanbul saatine göre takvim ayı); aşılınca yapay zekâ çağrılmaz
    ai_monthly_budget_usd: float = 50.0
    # Milyon token başına fiyat (ABD doları); varsayılanlar claude-sonnet-5-5 içindir, model değişirse güncelleyin
    ai_price_in_per_mtok: float = 2.0
    ai_price_out_per_mtok: float = 10.0
    # Şikâyet asistanı: güvenli ve rutin cevapları kendisi gönderir; kapalıysa her cevap taslak olarak bekler
    assistant_auto_reply: bool = True

    # E-posta (şikâyetin mercie iletilmesi): SMTP_HOST boşsa sahte posta kutusu kullanılır
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_user: str | None = None
    smtp_password: str | None = None
    smtp_from: str | None = None
    # True: düz bağlantı + STARTTLS (587); False: doğrudan TLS (465)
    smtp_starttls: bool = True
    smtp_timeout_sec: float = 30.0

    seed_admin_email: str = "admin@example.org"
    seed_admin_password: str | None = None
    seed_demo_data: bool = True

    @field_validator(
        "field_encryption_key",
        "seed_admin_password",
        "whatsapp_phone_number_id",
        "whatsapp_business_account_id",
        "whatsapp_access_token",
        "whatsapp_app_secret",
        "whatsapp_verify_token",
        "whatsapp_app_id",
        "whatsapp_default_district",
        "tunnel_metrics_url",
        "backup_status_file",
        "sentry_dsn",
        "anthropic_api_key",
        "smtp_host",
        "smtp_user",
        "smtp_password",
        "smtp_from",
        mode="before",
    )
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
            if self.seed_demo_data:
                raise ValueError("Production ortamında SEED_DEMO_DATA=false olmalıdır (demo üyeler yüklenmez).")
            if not self.whatsapp_mock_mode and not (
                self.whatsapp_app_secret and self.whatsapp_verify_token and self.whatsapp_access_token
            ):
                raise ValueError("Gerçek modda WhatsApp anahtarları (.env) zorunludur.")
            # Hat mock iken (env_olustur.py çıktısı) anahtar boş olabilir; gerçek hatta geçmeden operatör doldurur
            if not self.whatsapp_mock_mode:
                if self.ai_provider == "mock":
                    raise ValueError(
                        "Gerçek WhatsApp hattında sahte (mock) yapay zekâ kullanılamaz: "
                        "AI_PROVIDER=anthropic ve ANTHROPIC_API_KEY (.env) ayarlayın."
                    )
                if not self.anthropic_api_key:
                    raise ValueError("AI_PROVIDER=anthropic için ANTHROPIC_API_KEY (.env) zorunludur.")
        return self

    @property
    def webhook_app_secret(self) -> str | None:
        """İmza doğrulama anahtarı. Mock modda ve anahtar yoksa sabit geliştirme anahtarı kullanılır."""
        if self.whatsapp_app_secret:
            return self.whatsapp_app_secret
        return "mock-app-secret" if self.whatsapp_mock_mode else None

    @property
    def webhook_verify_token(self) -> str | None:
        if self.whatsapp_verify_token:
            return self.whatsapp_verify_token
        return "mock-verify-token" if self.whatsapp_mock_mode else None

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
