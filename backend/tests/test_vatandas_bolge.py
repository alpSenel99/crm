"""Numaraya varsayılan bölge: yeni WhatsApp kişileri WHATSAPP_DEFAULT_DISTRICT bölgesine düşer."""

from __future__ import annotations

import logging

from sqlalchemy import select

from app.core.config import get_settings
from app.models import Conversation, Member
from app.whatsapp import webhook_payloads as wp
from tests.conftest import get_district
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
