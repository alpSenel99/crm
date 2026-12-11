"""Şikâyet ve mercii veri modeli, mercii rehberi API'si."""

from __future__ import annotations

import uuid

from app.models import Authority, Complaint, Conversation, Member
from app.models.complaint import COMPLAINT_CATEGORIES
from app.models.enums import ComplaintStatus, Urgency, UserRole
from app.rbac.roles import Perm, has_permission
from tests.conftest import auth, get_district
from tests.helpers import rand_phone

URL = "/api/v1/authorities"


def _body(**kw):
    return {"name": "Kadıköy Belediyesi", "email": "temizlik@kadikoy.example", "categories": ["Temizlik ve çöp"], **kw}


async def test_authority_crud_is_region_scoped(client, ctx, db):
    kad, usk = ctx["kadikoy"], await get_district(db, "Üsküdar")
    t = ctx["tokens"]
    # ilçe yöneticisi kendi ilçesine ekler
    r = await client.post(URL, json=_body(province_id=34, district_id=kad.id), headers=auth(t["ilce_kad"]))
    assert r.status_code == 201, r.text
    aid = r.json()["id"]
    assert r.json()["is_active"] is True
    # başka ilçeye ve kapsamsız (genel) olarak ekleyemez
    r = await client.post(URL, json=_body(province_id=34, district_id=usk.id), headers=auth(t["ilce_kad"]))
    assert r.status_code == 403
    r = await client.post(URL, json=_body(), headers=auth(t["ilce_kad"]))
    assert r.status_code == 403
    # gönüllü ekleyemez, listeleyemez
    r = await client.post(URL, json=_body(province_id=34, district_id=kad.id), headers=auth(t["gonullu"]))
    assert r.status_code == 403
    assert (await client.get(URL, headers=auth(t["gonullu"]))).status_code == 403
    # geçersiz e-posta ve geçersiz kategori
    r = await client.post(
        URL, json=_body(email="yanlis", province_id=34, district_id=kad.id), headers=auth(t["ilce_kad"])
    )
    assert r.status_code == 422
    r = await client.post(
        URL, json=_body(categories=["Uydurma"], province_id=34, district_id=kad.id), headers=auth(t["ilce_kad"])
    )
    assert r.status_code == 422
    # il yöneticisi ilini ve ilçesini ekler; başka ile ekleyemez
    r = await client.post(URL, json=_body(province_id=34), headers=auth(t["il_ist"]))
    assert r.status_code == 201
    r = await client.post(URL, json=_body(province_id=6), headers=auth(t["il_ist"]))
    assert r.status_code == 403
    # genel mercii yalnızca merkez
    r = await client.post(URL, json=_body(name="Genel"), headers=auth(t["super"]))
    assert r.status_code == 201
    gid = r.json()["id"]
    r = await client.patch(f"{URL}/{gid}", json={"notes": "x"}, headers=auth(t["ilce_kad"]))
    assert r.status_code == 403
    # güncelleme
    r = await client.patch(f"{URL}/{aid}", json={"notes": "Hafta içi", "is_active": False}, headers=auth(t["ilce_kad"]))
    assert r.status_code == 200 and r.json()["notes"] == "Hafta içi" and r.json()["is_active"] is False
    # ilçe yöneticisi Çankaya merciini göremez/güncelleyemez; genel olanı listede görür
    r = await client.post(
        URL, json=_body(name="Çankaya", province_id=6, district_id=ctx["cankaya"].id), headers=auth(t["super"])
    )
    cid = r.json()["id"]
    assert (await client.patch(f"{URL}/{cid}", json={"notes": "x"}, headers=auth(t["ilce_kad"]))).status_code == 404
    names = {a["name"] for a in (await client.get(URL, headers=auth(t["ilce_kad"]))).json()}
    assert "Genel" in names and "Çankaya" not in names and "Kadıköy Belediyesi" in names
    # üst kapsam (il) altındaki ilçe merciini görür
    names = {a["name"] for a in (await client.get(URL, headers=auth(t["il_ist"]))).json()}
    assert "Kadıköy Belediyesi" in names and "Çankaya" not in names


async def test_complaint_table_roundtrip(db):
    m = Member(full_name="Şikâyetçi", search_key="sikayetci", phone=rand_phone())
    db.add(m)
    await db.commit()
    c = Complaint(member_id=m.id, summary="Sokak lambası yanmıyor")
    db.add(c)
    await db.commit()
    await db.refresh(c)
    assert c.status == ComplaintStatus.NEW and c.needs_review is False and c.urgency == Urgency.NORMAL
    assert c.evidence_asset_ids == [] and c.message_ids == []
    a = Authority(name="Test", email="a@b.example", categories=["Gürültü"])
    db.add(a)
    await db.commit()
    assert a.is_active is True
    conv = Conversation(member_id=m.id)
    db.add(conv)
    await db.commit()
    await db.refresh(conv)
    assert conv.assistant_intro_sent_at is None
    assert len(COMPLAINT_CATEGORIES) == 10 and COMPLAINT_CATEGORIES[0] == "Yol ve kaldırım"
    assert isinstance(uuid.UUID(str(c.id)), uuid.UUID)


def test_complaint_permissions():
    assert has_permission(UserRole.DISTRICT_ADMIN, Perm.AUTHORITY_MANAGE)
    assert has_permission(UserRole.DISTRICT_ADMIN, Perm.COMPLAINT_MANAGE)
    assert has_permission(UserRole.VOLUNTEER, Perm.COMPLAINT_READ)
    assert not has_permission(UserRole.VOLUNTEER, Perm.COMPLAINT_MANAGE)
    assert not has_permission(UserRole.VOLUNTEER, Perm.AUTHORITY_MANAGE)
