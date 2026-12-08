"""Testlerde paylaşılan yardımcılar (fixture'lar conftest.py'de)."""

from __future__ import annotations

import json
import uuid

from app.core.config import get_settings
from app.whatsapp.signature import sign
from tests.conftest import auth

WEBHOOK = "/api/v1/webhooks/whatsapp"


def rand_phone(suffix: str = "") -> str:
    base = f"90532{uuid.uuid4().int % 10**7:07d}"
    return base[: len(base) - len(suffix)] + suffix if suffix else base


async def post_signed(client, payload: dict, secret: str | None = None):
    body = json.dumps(payload).encode()
    sig = sign(body, secret or get_settings().webhook_app_secret)
    return await client.post(
        WEBHOOK, content=body, headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"}
    )


async def create_member(client, token, **kw):
    body = {"full_name": "Deneme Üye", "phone": rand_phone()} | kw
    r = await client.post("/api/v1/members", json=body, headers=auth(token))
    assert r.status_code == 201, r.text
    return r.json()


TEXT_TEMPLATE = {
    "category": "UTILITY",
    "language": "tr",
    "parameter_format": "NAMED",
    "components": [
        {
            "type": "BODY",
            "text": "Sayın {{uye_adi}}, toplantımız {{yer}} adresinde yapılacaktır.",
            "example": {
                "body_text_named_params": [
                    {"param_name": "uye_adi", "example": "Ayşe"},
                    {"param_name": "yer", "example": "İl Başkanlığı"},
                ]
            },
        }
    ],
    "variable_mapping": {"uye_adi": "member.first_name", "yer": "static"},
}


async def approved_template(client, token) -> dict:
    body = TEXT_TEMPLATE | {"name": f"test_toplanti_{uuid.uuid4().hex[:6]}"}
    r = await client.post("/api/v1/templates", json=body, headers=auth(token))
    assert r.status_code == 201, r.text
    assert r.json()["status"] == "DRAFT"
    s = await client.post(f"/api/v1/templates/{r.json()['id']}/submit", headers=auth(token))
    assert s.status_code == 200, s.text
    assert s.json()["status"] == "APPROVED"  # mock modda anında onay
    return s.json()
