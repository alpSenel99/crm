"""Faz 5: canlı ortam korumaları, hata izleme gizliliği, sistem sağlığı ve uyarılar."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

import httpx
import pytest
from sqlalchemy import func, select

from app.core.config import Settings, get_settings
from app.core.monitoring import scrub_event
from app.models import Notification, User
from app.models.enums import UserRole
from app.services import health
from tests.conftest import auth


class FakeRedis:
    def __init__(self, queue: int = 0) -> None:
        self.data: dict[str, str] = {}
        self.queue = queue

    async def llen(self, key: str) -> int:
        return self.queue

    async def get(self, key: str):
        return self.data.get(key)

    async def set(self, key: str, value: str, nx: bool = False, ex: int | None = None) -> bool:
        if nx and key in self.data:
            return False
        self.data[key] = value
        return True

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)


def _prod(**kw) -> dict:
    return {
        "_env_file": None,
        "app_env": "production",
        "secret_key": "x" * 48,
        "field_encryption_key": "k" * 44,
        "seed_demo_data": False,
    } | kw


def test_production_guards():
    Settings(**_prod())
    for bad in ({"seed_demo_data": True}, {"field_encryption_key": None}, {"secret_key": "degistirin-" + "x" * 40}):
        with pytest.raises(ValueError):
            Settings(**_prod(**bad))


_REAL_LINE = {
    "whatsapp_mock_mode": False,
    "whatsapp_app_secret": "s",
    "whatsapp_verify_token": "v",
    "whatsapp_access_token": "t",
}


def test_production_refuses_mock_ai_on_real_whatsapp_line():
    with pytest.raises(ValueError, match="sahte"):
        Settings(**_prod(**_REAL_LINE, ai_provider="mock"))
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        Settings(**_prod(**_REAL_LINE, ai_provider="anthropic", anthropic_api_key=""))
    Settings(**_prod(**_REAL_LINE, ai_provider="anthropic", anthropic_api_key="sk-ant-x"))
    # Hat henüz mock iken (env_olustur.py çıktısı) anahtar boş bırakılabilir; operatör sonra doldurur
    Settings(**_prod(ai_provider="anthropic", anthropic_api_key="", whatsapp_mock_mode=True))
    Settings(**_prod(ai_provider="mock", whatsapp_mock_mode=True))


def _env_generator():
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "ops" / "env_olustur.py"
    if not path.exists():
        pytest.skip("ops/env_olustur.py bu ortamda yok (konteyner yalnızca backend/ klasörünü görür)")
    spec = importlib.util.spec_from_file_location("env_olustur", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_env_generator_output_passes_production_guards():
    text = _env_generator().build("panel.ornek.org", "it@ornek.org")
    env = {}
    for line in text.splitlines():
        if line and not line.startswith("#") and "=" in line:
            k, _, v = line.partition("=")
            env[k.lower()] = v
    assert env["ai_provider"] == "anthropic" and env["anthropic_api_key"] == ""
    assert env["ai_monthly_budget_usd"] == "50" and env["assistant_auto_reply"] == "false"
    assert env["smtp_host"] == "" and "smtp_port" in env and "smtp_from" in env
    assert env["whatsapp_default_district"] == "İstanbul/Bakırköy"
    s = Settings(_env_file=None, **env)
    assert s.is_production and s.ai_provider == "anthropic" and s.assistant_auto_reply is False
    assert s.whatsapp_default_district == "İstanbul/Bakırköy"


def test_scrub_event_removes_personal_data():
    event = {
        "request": {
            "data": {"phone": "905551112233"},
            "cookies": {"crm_refresh": "x"},
            "query_string": "q=Ayşe",
            "headers": {"Authorization": "Bearer t", "Cookie": "c", "User-Agent": "ua"},
        },
        "user": {"email": "a@b.c"},
        "logentry": {"message": "Gönderilemedi: 905551112233", "params": ["905551112233"]},
        "exception": {"values": [{"value": "numara 905551112233 geçersiz"}]},
    }
    out = scrub_event(event)
    assert out["request"] == {"headers": {"User-Agent": "ua"}}
    assert "user" not in out and "params" not in out["logentry"]
    assert "905551112233" not in str(out) and "90555***2233" in out["logentry"]["message"]


async def test_alerts_once_and_reset_on_recovery(db, ctx, tmp_path):
    status = tmp_path / "son-basarili-yedek"
    status.write_text((datetime.now(UTC) - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%SZ"))
    s = get_settings().model_copy(update={"backup_status_file": str(status), "whatsapp_mock_mode": True})
    redis = FakeRedis()
    supers = (
        await db.execute(
            select(func.count()).select_from(User).where(User.role == UserRole.SUPER_ADMIN, User.is_active)
        )
    ).scalar_one()

    async def alerts() -> int:
        return (
            await db.execute(select(func.count()).select_from(Notification).where(Notification.type == "system"))
        ).scalar_one()

    before = await alerts()
    async with httpx.AsyncClient() as http:
        checks = await health.check_and_alert(db, redis, s, http)
        assert {c.key: c.state for c in checks}["backup"] == "error"
        assert await alerts() == before + supers
        await health.check_and_alert(db, redis, s, http)  # aynı sorun: tekrar uyarı yok
        assert await alerts() == before + supers

        status.write_text(datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"))
        checks = await health.check_and_alert(db, redis, s, http)
        assert {c.key: c.state for c in checks}["backup"] == "ok"
        assert "health:alert:backup" not in redis.data
        assert health.LAST_RUN_KEY in redis.data


async def test_worker_and_queue_checks(db):
    now = datetime.now(UTC)
    s = get_settings().model_copy(update={"backup_status_file": None, "whatsapp_mock_mode": True})
    async with httpx.AsyncClient() as http:
        redis = FakeRedis(queue=5000)
        by_key = {c.key: c for c in await health.run_checks(db, redis, s, http, now)}
        assert by_key["worker"].state == "warn" and by_key["queue"].state == "warn"
        assert "backup" not in by_key and "meta_token" not in by_key

        redis.data[health.LAST_RUN_KEY] = (now - timedelta(minutes=40)).isoformat()
        by_key = {c.key: c for c in await health.run_checks(db, redis, s, http, now)}
        assert by_key["worker"].state == "error" and "40 dakikadır" in by_key["worker"].detail


async def test_health_endpoint_super_only(client, ctx):
    tk = ctx["tokens"]
    assert (await client.get("/api/v1/system/health", headers=auth(tk["il_ist"]))).status_code == 403
    r = await client.get("/api/v1/system/health", headers=auth(tk["super"]))
    assert r.status_code == 200, r.text
    keys = {c["key"] for c in r.json()["checks"]}
    assert {"worker", "queue", "meta_failures", "webhook"} <= keys
