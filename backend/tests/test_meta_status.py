"""Meta bağlantı teşhisi: ayar raporu, Graph API cevapları, tünel ve yetki."""

from __future__ import annotations

import httpx
import pytest

from app.core.config import get_settings
from app.whatsapp import diagnostics as diag
from tests.conftest import auth


def _settings(**kw):
    base = {
        "whatsapp_mock_mode": False,
        "whatsapp_access_token": "test-token",
        "whatsapp_phone_number_id": "111",
        "whatsapp_business_account_id": "222",
        "whatsapp_app_secret": "s",
        "whatsapp_verify_token": "v",
        "tunnel_metrics_url": "http://cloudflared:2000",
    }
    return get_settings().model_copy(update=base | kw)


def _http(handler) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


def test_config_report_never_returns_values():
    report = diag.config_report(_settings(whatsapp_app_id=None))
    by_key = {r["key"]: r for r in report}
    assert by_key["WHATSAPP_ACCESS_TOKEN"] == {
        "key": "WHATSAPP_ACCESS_TOKEN",
        "label": by_key["WHATSAPP_ACCESS_TOKEN"]["label"],
        "required": True,
        "set": True,
    }
    assert by_key["WHATSAPP_APP_ID"]["set"] is False and by_key["WHATSAPP_APP_ID"]["required"] is False
    assert "test-token" not in str(report)


async def test_graph_ok_and_tunnel():
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.host == "cloudflared":
            return httpx.Response(200, json={"hostname": "abc.trycloudflare.com"})
        assert req.headers["authorization"] == "Bearer test-token"
        if req.url.path.endswith("/111"):
            return httpx.Response(
                200, json={"display_phone_number": "+1 555 0100", "verified_name": "Test", "quality_rating": "GREEN"}
            )
        return httpx.Response(200, json={"name": "Test İşletme"})

    s = _settings()
    async with _http(handler) as http:
        graph = await diag.check_graph(s, http)
        tunnel = await diag.check_tunnel(s, http)
    assert graph["phone"]["ok"] and graph["phone"]["verified_name"] == "Test"
    assert graph["account"] == {"ok": True, "error": None, "name": "Test İşletme"}
    assert tunnel["running"] and tunnel["webhook_url"] == "https://abc.trycloudflare.com/api/v1/webhooks/whatsapp"


@pytest.mark.parametrize(
    ("code", "expected"),
    [(190, "süresi dolmuş"), (100, "Kimlik bulunamadı"), (10, "izni yok"), (2, "Meta hatası")],
)
async def test_graph_errors_are_explained(code, expected):
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": {"code": code, "message": "x"}})

    async with _http(handler) as http:
        graph = await diag.check_graph(_settings(), http)
    assert graph["phone"]["ok"] is False and expected in graph["phone"]["error"]


async def test_unreachable_meta_and_closed_tunnel():
    def handler(req: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("yok", request=req)

    async with _http(handler) as http:
        graph = await diag.check_graph(_settings(), http)
        tunnel = await diag.check_tunnel(_settings(), http)
        no_token = await diag.check_graph(_settings(whatsapp_access_token=None), http)
    assert "ulaşılamadı" in graph["phone"]["error"]
    assert tunnel == {"configured": True, "running": False, "public_url": None, "webhook_url": None}
    assert no_token == {"phone": None, "account": None}


async def test_status_endpoint_super_only(client, ctx):
    tk = ctx["tokens"]
    assert (await client.get("/api/v1/system/whatsapp-status", headers=auth(tk["ilce_kad"]))).status_code == 403
    r = await client.get("/api/v1/system/whatsapp-status", headers=auth(tk["super"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["mode"] == "mock" and body["phone"] is None
    assert body["webhook_path"] == "/api/v1/webhooks/whatsapp"
    assert {c["key"] for c in body["config"]} >= {"WHATSAPP_ACCESS_TOKEN", "WHATSAPP_VERIFY_TOKEN"}
    assert "received_24h" in body["webhook"]


# ------------------------------------------------------------------ yapay zekâ bağlantısı
async def test_ai_status_super_only_and_never_leaks_key(client, ctx, monkeypatch):
    tk = ctx["tokens"]
    assert (await client.get("/api/v1/system/ai-status", headers=auth(tk["ilce_kad"]))).status_code == 403
    monkeypatch.setattr(get_settings(), "anthropic_api_key", "sk-ant-gizli-deger")
    r = await client.get("/api/v1/system/ai-status", headers=auth(tk["super"]))
    assert r.status_code == 200, r.text
    body = r.json()
    assert "sk-ant-gizli-deger" not in r.text
    assert body["key_set"] is True
    assert body["provider"] == "mock" and body["active"] == "mock"
    assert body["monthly_budget_usd"] == get_settings().ai_monthly_budget_usd
    assert "month_spend_usd" in body and "auto_reply" in body and body["real_line"] is False


async def test_ai_test_with_mock_does_not_pretend(client, ctx, mock_ai):
    tk = ctx["tokens"]
    assert (await client.post("/api/v1/system/ai-test", headers=auth(tk["ilce_kad"]))).status_code == 403
    r = await client.post("/api/v1/system/ai-test", headers=auth(tk["super"]))
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is False
    assert "sahte" in r.json()["message"].lower()
    assert mock_ai.calls == []


async def test_ai_test_calls_real_provider_and_records_usage(client, ctx, db):
    from app.ai import AiResult, set_ai_provider
    from app.ai.usage import month_spend

    class FakeReal:
        calls = 0

        async def complete_json(self, *, system, user, schema):
            FakeReal.calls += 1
            return AiResult(data={"ok": True}, input_tokens=20, output_tokens=5)

    set_ai_provider(FakeReal())
    try:
        before = await month_spend(db)
        r = await client.post("/api/v1/system/ai-test", headers=auth(ctx["tokens"]["super"]))
    finally:
        set_ai_provider(None)
    assert r.status_code == 200, r.text
    assert r.json()["ok"] is True and FakeReal.calls == 1
    assert await month_spend(db) > before


async def test_ai_test_reports_provider_error(client, ctx):
    from app.ai import AiError, set_ai_provider

    class Broken:
        async def complete_json(self, *, system, user, schema):
            raise AiError("Yapay zekâ servisi hata döndü (HTTP 401).")

    set_ai_provider(Broken())
    try:
        r = await client.post("/api/v1/system/ai-test", headers=auth(ctx["tokens"]["super"]))
    finally:
        set_ai_provider(None)
    assert r.status_code == 200
    assert r.json()["ok"] is False and "401" in r.json()["message"]
