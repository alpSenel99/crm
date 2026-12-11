"""Yapay zekâ katmanı: sağlayıcı, kişisel bilgi maskeleme, harcama sınırı ve sağlık kontrolü."""

from __future__ import annotations

import json
from datetime import UTC, datetime

import anthropic
import httpx
import httpx2
import pytest

from app.ai import (
    AiBudgetExceeded,
    AiError,
    AiResult,
    AnthropicProvider,
    MockAiProvider,
    ensure_budget,
    get_ai_provider,
    month_spend,
    record_usage,
    redact,
    set_ai_provider,
)
from app.core.config import Settings, get_settings
from app.services import health

SCHEMA = {
    "type": "object",
    "properties": {
        "kategori": {"type": "string", "enum": ["Temizlik ve çöp", "Yol ve kaldırım", "Diğer"]},
        "ozet": {"type": "string"},
        "acil": {"type": "boolean"},
    },
    "required": ["kategori", "ozet", "acil"],
    "additionalProperties": False,
}


# ------------------------------------------------------------------ maskeleme
def test_redact_masks_personal_data():
    t = "Ben Ayşe Yılmaz, 0555 111 22 33, TC 10000000146, ayse@ornek.com, TR330006100519786457841326"
    out = redact(t, names=["Ayşe Yılmaz"])
    assert out == "Ben [AD] [AD], [TELEFON], TC [TC], [EPOSTA], [IBAN]"
    # TC algoritmasına uymuyor
    assert redact("Sokakta 12345678901 numaralı direk", names=[]) == "Sokakta 12345678901 numaralı direk"


def test_redact_names_case_and_turkish_insensitive():
    names = ["İsmail Işık"]
    assert redact("ISMAIL ışık geldi", names=names) == "[AD] [AD] geldi"
    assert redact("ismail isik, İSMAİL IŞIK", names=names) == "[AD] [AD], [AD] [AD]"
    assert redact("Ismail'in evi", names=names) == "[AD]'in evi"
    # kelime içinde geçen parça maskelenmez
    assert redact("Işıklar yandı", names=names) == "Işıklar yandı"


def test_redact_phone_variants():
    assert redact("+90 532 123 45 67 arayın", names=[]) == "[TELEFON] arayın"
    assert redact("05321234567", names=[]) == "[TELEFON]"
    assert redact("(0212) 555 11 22", names=[]) == "[TELEFON]"
    assert redact("Kapı no 12, daire 3", names=[]) == "Kapı no 12, daire 3"


def test_redact_tc_checksum():
    assert redact("10000000146", names=[]) == "[TC]"
    assert redact("10000000147", names=[]) == "10000000147"  # 11. hane tutmuyor
    assert redact("10000000156", names=[]) == "10000000156"  # 10. hane tutmuyor
    assert redact("00000000000", names=[]) == "00000000000"  # ilk hane 0 olamaz


# ------------------------------------------------------------------ sağlayıcı seçimi ve mock
def test_provider_override_and_mock_fixture(mock_ai):
    assert get_ai_provider() is mock_ai
    other = MockAiProvider()
    set_ai_provider(other)
    assert get_ai_provider() is other
    set_ai_provider(mock_ai)


async def test_mock_provider_rule_based(mock_ai):
    r = await mock_ai.complete_json(system="s", user="Sokakta çöp toplanmıyor", schema=SCHEMA)
    assert r.data["kategori"] == "Temizlik ve çöp"
    assert set(r.data) == {"kategori", "ozet", "acil"}
    assert r.input_tokens > 0 and r.output_tokens > 0
    assert mock_ai.calls[-1]["user"] == "Sokakta çöp toplanmıyor"

    r = await mock_ai.complete_json(system="s", user="Merhaba", schema=SCHEMA)
    assert r.data["kategori"] == "Diğer"


async def test_mock_provider_next_response(mock_ai):
    mock_ai.next_response = {"kategori": "Yol ve kaldırım", "ozet": "çukur", "acil": True}
    r = await mock_ai.complete_json(system="s", user="x", schema=SCHEMA)
    assert r.data == {"kategori": "Yol ve kaldırım", "ozet": "çukur", "acil": True}

    mock_ai.next_response = {"kategori": "Uydurma", "ozet": "x", "acil": False}
    with pytest.raises(AiError):
        await mock_ai.complete_json(system="s", user="x", schema=SCHEMA)


# ------------------------------------------------------------------ Anthropic sağlayıcısı (sahte HTTP)
def _anthropic_reply(text: str, *, stop_reason: str = "end_turn") -> dict:
    return {
        "id": "msg_test",
        "type": "message",
        "role": "assistant",
        "model": "claude-sonnet-5-5",
        "content": [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": 321, "output_tokens": 45},
    }


def _provider(reply: dict, seen: list[dict]) -> AnthropicProvider:
    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append({"headers": dict(request.headers), "body": json.loads(request.content)})
        return httpx2.Response(200, json=reply)

    s = get_settings().model_copy(update={"ai_provider": "anthropic", "anthropic_api_key": "sk-ant-test-anahtar"})
    http = anthropic.DefaultAsyncHttpxClient(transport=httpx2.MockTransport(handler))
    return AnthropicProvider(s, http_client=http)


async def test_anthropic_provider_parses_json_and_counts_tokens():
    seen: list[dict] = []
    good = {"kategori": "Temizlik ve çöp", "ozet": "çöp", "acil": False}
    p = _provider(_anthropic_reply(json.dumps(good, ensure_ascii=False)), seen)
    r = await p.complete_json(system="sistem talimatı", user="çöp var", schema=SCHEMA)
    assert r.data == good
    assert (r.input_tokens, r.output_tokens) == (321, 45)

    body = seen[0]["body"]
    assert body["model"] == "claude-sonnet-5-5"
    assert body["output_config"]["format"] == {"type": "json_schema", "schema": SCHEMA}
    assert body["system"] == "sistem talimatı"
    assert body["messages"] == [{"role": "user", "content": "çöp var"}]
    assert seen[0]["headers"]["authorization"] == "Bearer sk-ant-test-anahtar"
    # reddedilen istek aynı çağrıda yedek modelde tekrarlanır
    assert body["fallbacks"] == "default"
    assert "server-side-fallback-2026-07-01" in seen[0]["headers"]["anthropic-beta"]
    assert p.client.timeout == 30.0

    # şemaya uymayan cevap
    p = _provider(_anthropic_reply(json.dumps({"kategori": "Uydurma", "ozet": "x", "acil": False})), [])
    with pytest.raises(AiError):
        await p.complete_json(system="s", user="u", schema=SCHEMA)
    # JSON olmayan cevap
    p = _provider(_anthropic_reply("bu json değil"), [])
    with pytest.raises(AiError):
        await p.complete_json(system="s", user="u", schema=SCHEMA)
    # reddedilen istek
    p = _provider(_anthropic_reply("", stop_reason="refusal"), [])
    with pytest.raises(AiError):
        await p.complete_json(system="s", user="u", schema=SCHEMA)


def test_settings_require_key_for_anthropic_in_production():
    base = {
        "app_env": "production",
        "secret_key": "x" * 40,
        "field_encryption_key": "k",
        "seed_demo_data": False,
        "ai_provider": "anthropic",
    }
    with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
        Settings(**base, anthropic_api_key="")
    assert Settings(**base, anthropic_api_key="sk-ant-x").anthropic_api_key == "sk-ant-x"


# ------------------------------------------------------------------ harcama
async def test_budget_exceeded_raises(db, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "ai_monthly_budget_usd", 0.01)
    await record_usage(db, AiResult(data={}, input_tokens=1_000_000, output_tokens=0))
    assert await month_spend(db) >= s.ai_price_in_per_mtok
    with pytest.raises(AiBudgetExceeded):
        await ensure_budget(db)
    monkeypatch.setattr(s, "ai_monthly_budget_usd", 1_000_000.0)
    await ensure_budget(db)


async def test_health_reports_ai_budget(db):
    await record_usage(db, AiResult(data={}, input_tokens=1000, output_tokens=1000))
    spent = await month_spend(db)
    assert spent > 0
    now = datetime.now(UTC)

    async def state(budget: float) -> str:
        s = get_settings().model_copy(
            update={"ai_monthly_budget_usd": budget, "backup_status_file": None, "whatsapp_mock_mode": True}
        )
        async with httpx.AsyncClient() as http:
            checks = {c.key: c for c in await health.run_checks(db, _NullRedis(), s, http, now)}
        return checks["ai_budget"].state

    assert await state(spent * 10) == "ok"
    assert await state(spent / 0.85) == "warn"
    assert await state(spent / 1.1) == "error"


class _NullRedis:
    async def llen(self, key: str) -> int:
        return 0

    async def get(self, key: str) -> None:
        return None
