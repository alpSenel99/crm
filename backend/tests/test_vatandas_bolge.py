"""Numaraya varsayılan bölge: yeni WhatsApp kişileri WHATSAPP_DEFAULT_DISTRICT bölgesine düşer."""

from __future__ import annotations

import logging

from sqlalchemy import select

from app.core.config import get_settings
from app.models import Conversation, Member
from app.whatsapp import webhook_payloads as wp
from tests.conftest import auth, get_district
from tests.helpers import post_signed, rand_phone


async def _member(db, phone: str) -> Member:
    db.expire_all()
    return (await db.execute(select(Member).where(Member.phone == phone))).scalar_one()


async def test_new_contact_gets_default_district(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_default_district", "İstanbul/Bakırköy")
    phone = rand_phone()
    await post_signed(client, wp.inbound_message(phone, text="Merhaba"))
    member = await _member(db, phone)
    bakirkoy = await get_district(db, "Bakırköy")
    assert (member.province_id, member.district_id) == (34, bakirkoy.id)
    conv = (await db.execute(select(Conversation).where(Conversation.member_id == member.id))).scalar_one()
    assert conv.district_id == bakirkoy.id


async def test_existing_regionless_contact_is_filled_but_regioned_is_kept(client, db, monkeypatch):
    # 1) ayarsız yazan kişi bölgesiz oluşur; ayar açılıp tekrar yazınca Bakırköy olur
    phone = rand_phone()
    await post_signed(client, wp.inbound_message(phone, text="Merhaba"))
    assert (await _member(db, phone)).district_id is None

    monkeypatch.setattr(get_settings(), "whatsapp_default_district", "İstanbul/Bakırköy")
    await post_signed(client, wp.inbound_message(phone, text="Tekrar"))
    bakirkoy = await get_district(db, "Bakırköy")
    assert (await _member(db, phone)).district_id == bakirkoy.id

    # 2) Kadıköy'e kayıtlı üye yazınca Kadıköy'de kalır
    kadikoy = await get_district(db, "Kadıköy")
    phone2 = rand_phone()
    db.add(Member(full_name="Kadıköylü", search_key="kadikoylu", phone=phone2, province_id=34, district_id=kadikoy.id))
    await db.commit()
    await post_signed(client, wp.inbound_message(phone2, text="Merhaba"))
    assert (await _member(db, phone2)).district_id == kadikoy.id


async def test_unknown_default_district_does_not_break_webhook(client, db, monkeypatch):
    monkeypatch.setattr(get_settings(), "whatsapp_default_district", "İstanbul/Bakirkoy")
    phone = rand_phone()
    # Alembic fileConfig mevcut logger'ları kapatabilir; bu yüzden logger açılıp doğrudan işleyici bağlanır
    records: list[logging.LogRecord] = []
    handler = logging.Handler(level=logging.ERROR)
    handler.emit = records.append  # type: ignore[method-assign]
    webhook_log = logging.getLogger("app.webhook")
    monkeypatch.setattr(webhook_log, "disabled", False)
    webhook_log.addHandler(handler)
    try:
        r = await post_signed(client, wp.inbound_message(phone, text="Merhaba"))
    finally:
        webhook_log.removeHandler(handler)
    assert r.status_code == 200 and r.json()["messages"] == 1
    member = await _member(db, phone)
    assert member.district_id is None and member.province_id is None
    assert any(rec.levelno == logging.ERROR and "WHATSAPP_DEFAULT_DISTRICT" in rec.getMessage() for rec in records)


# ------------------------------------------------------------------ mahalle alanı
async def test_neighborhood_list_endpoint(client, ctx, db):
    bakirkoy = await get_district(db, "Bakırköy")
    r = await client.get(f"/api/v1/regions/districts/{bakirkoy.id}/neighborhoods", headers=auth(ctx["tokens"]["super"]))
    assert r.status_code == 200 and "Yeşilköy" in r.json() and len(r.json()) == 15
    # listesi tanımlı olmayan ilçe: boş liste
    r = await client.get(
        f"/api/v1/regions/districts/{ctx['kadikoy'].id}/neighborhoods", headers=auth(ctx["tokens"]["super"])
    )
    assert r.status_code == 200 and r.json() == []


async def test_member_neighborhood_validated_and_filterable(client, ctx, db):
    h = auth(ctx["tokens"]["super"])
    bakirkoy = await get_district(db, "Bakırköy")

    def body(district_id, neighborhood):
        return {
            "full_name": "Mahalle Üyesi",
            "phone": rand_phone(),
            "province_id": 34,
            "district_id": district_id,
            "neighborhood": neighborhood,
        }

    r = await client.post("/api/v1/members", json=body(bakirkoy.id, "Yeşilköy"), headers=h)
    assert r.status_code == 201 and r.json()["neighborhood"] == "Yeşilköy"
    first_id = r.json()["id"]

    r = await client.post("/api/v1/members", json=body(bakirkoy.id, "Moda"), headers=h)
    assert r.status_code == 422 and r.json()["detail"] == "Mahalle bu ilçenin listesinde yok."

    r = await client.post("/api/v1/members", json=body(ctx["kadikoy"].id, "Moda"), headers=h)
    assert r.status_code == 201 and r.json()["neighborhood"] == "Moda"
    kadikoy_id = r.json()["id"]

    # boş metin -> None
    r = await client.post("/api/v1/members", json=body(bakirkoy.id, "  "), headers=h)
    assert r.status_code == 201 and r.json()["neighborhood"] is None

    # güncelleme de doğrulanır
    r = await client.patch(f"/api/v1/members/{first_id}", json={"neighborhood": "Moda"}, headers=h)
    assert r.status_code == 422
    r = await client.patch(f"/api/v1/members/{first_id}", json={"neighborhood": "Basınköy"}, headers=h)
    assert r.status_code == 200 and r.json()["neighborhood"] == "Basınköy"
    r = await client.patch(f"/api/v1/members/{first_id}", json={"neighborhood": "Yeşilköy"}, headers=h)
    assert r.status_code == 200

    r = await client.post("/api/v1/segments/preview", json={"neighborhoods_any": ["Yeşilköy"]}, headers=h)
    assert r.status_code == 200
    ids = {m["id"] for m in r.json()["sample"]}
    assert ids == {first_id} and r.json()["total"] == 1 and kadikoy_id not in ids


async def test_default_region_also_fills_existing_open_conversation(client, db, monkeypatch):
    phone = rand_phone()
    await post_signed(client, wp.inbound_message(phone, text="Merhaba"))  # ayarsız: üye ve konuşma bölgesiz
    member = await _member(db, phone)
    member_id = member.id
    conv = (await db.execute(select(Conversation).where(Conversation.member_id == member_id))).scalar_one()
    assert member.district_id is None and conv.district_id is None

    monkeypatch.setattr(get_settings(), "whatsapp_default_district", "İstanbul/Bakırköy")
    await post_signed(client, wp.inbound_message(phone, text="Tekrar"))
    db.expire_all()
    bakirkoy = await get_district(db, "Bakırköy")
    conv = (await db.execute(select(Conversation).where(Conversation.member_id == member_id))).scalar_one()
    assert (conv.province_id, conv.district_id) == (34, bakirkoy.id)
