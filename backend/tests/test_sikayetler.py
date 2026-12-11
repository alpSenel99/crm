"""Şikâyet ve mercii veri modeli, mercii rehberi API'si."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models import Authority, Complaint, Conversation, Member
from app.models.complaint import COMPLAINT_CATEGORIES
from app.models.enums import ComplaintStatus, Urgency, UserRole
from app.rbac.roles import Perm, has_permission
from app.rbac.scoping import scope_query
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
    assert c.created_at is not None and c.id is not None
    assert len(COMPLAINT_CATEGORIES) == 10 and COMPLAINT_CATEGORIES[0] == "Yol ve kaldırım"


def test_complaint_permissions():
    assert has_permission(UserRole.DISTRICT_ADMIN, Perm.AUTHORITY_MANAGE)
    assert has_permission(UserRole.DISTRICT_ADMIN, Perm.COMPLAINT_MANAGE)
    assert has_permission(UserRole.VOLUNTEER, Perm.COMPLAINT_READ)
    assert not has_permission(UserRole.VOLUNTEER, Perm.COMPLAINT_MANAGE)
    assert not has_permission(UserRole.VOLUNTEER, Perm.AUTHORITY_MANAGE)


async def test_authority_patch_cannot_escape_scope(client, ctx, db):
    kad, usk = ctx["kadikoy"], await get_district(db, "Üsküdar")
    t = ctx["tokens"]
    r = await client.post(URL, json=_body(province_id=34, district_id=kad.id), headers=auth(t["ilce_kad"]))
    aid = r.json()["id"]
    # başka ilçeye taşıma
    r = await client.patch(f"{URL}/{aid}", json={"district_id": usk.id}, headers=auth(t["ilce_kad"]))
    assert r.status_code == 403
    # genel yapma (il ve ilçe null)
    r = await client.patch(f"{URL}/{aid}", json={"province_id": None, "district_id": None}, headers=auth(t["ilce_kad"]))
    assert r.status_code == 403
    # il düzeyine yükseltme de yapılamaz
    r = await client.patch(f"{URL}/{aid}", json={"district_id": None}, headers=auth(t["ilce_kad"]))
    assert r.status_code == 403
    # kayıt değişmedi
    got = [a for a in (await client.get(URL, headers=auth(t["ilce_kad"]))).json() if a["id"] == aid][0]
    assert got["district_id"] == kad.id and got["province_id"] == 34


async def test_authority_district_province_mismatch_is_422(client, ctx):
    r = await client.post(
        URL, json=_body(province_id=6, district_id=ctx["kadikoy"].id), headers=auth(ctx["tokens"]["super"])
    )
    assert r.status_code == 422
    ok = await client.post(URL, json=_body(province_id=34), headers=auth(ctx["tokens"]["super"]))
    r = await client.patch(
        f"{URL}/{ok.json()['id']}",
        json={"province_id": 6, "district_id": ctx["kadikoy"].id},
        headers=auth(ctx["tokens"]["super"]),
    )
    assert r.status_code == 422


async def test_volunteer_sees_only_assigned_complaints(ctx, db):
    vol = ctx["users"]["gonullu"]
    m = Member(full_name="Üye", search_key="uye-vol", phone=rand_phone())
    db.add(m)
    await db.commit()
    mine = Complaint(member_id=m.id, summary="benim", assigned_user_id=vol.id)
    other = Complaint(member_id=m.id, summary="başkasının")
    db.add_all([mine, other])
    await db.commit()
    rows = (await db.execute(scope_query(select(Complaint), Complaint, vol))).scalars().all()
    assert {c.id for c in rows} >= {mine.id} and other.id not in {c.id for c in rows}
    assert all(c.assigned_user_id == vol.id for c in rows)


# ------------------------------------------------------------------ şikâyet ekranları, mercie e-posta, durum haberi
CURL = "/api/v1/complaints"


def _png_bytes(color: str = "red") -> bytes:
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, format="PNG")
    return buf.getvalue()


async def _evidence(db, data: bytes | None = None, name: str = "foto.png"):
    import hashlib
    from pathlib import Path

    from app.core.config import get_settings
    from app.models import MediaAsset

    data = data if data is not None else _png_bytes()
    rel = f"test/{uuid.uuid4().hex}.png"
    path = Path(get_settings().media_root) / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    asset = MediaAsset(
        original_filename=name,
        mime_type="image/png",
        size_bytes=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        source="inbound",
        storage_path=rel,
    )
    db.add(asset)
    await db.flush()
    return asset


async def _complaint(db, ctx, *, name: str = "Zeynep Kaya", assets: int = 1, **kw):
    from datetime import UTC, datetime

    from app.services.messaging import get_or_open_conversation

    kad = ctx["kadikoy"]
    m = Member(
        full_name=name,
        search_key=name.lower(),
        phone=rand_phone(),
        province_id=34,
        district_id=kad.id,
        last_inbound_at=datetime.now(UTC),
        opt_in_status=False,
    )
    db.add(m)
    await db.flush()
    conv = await get_or_open_conversation(db, m)
    evidence = [await _evidence(db) for _ in range(assets)]
    c = Complaint(
        member_id=m.id,
        conversation_id=conv.id,
        province_id=34,
        district_id=kad.id,
        category="Temizlik ve çöp",
        neighborhood="Caferağa",
        summary="Moda Caddesi'nde çöpler 3 gündür alınmıyor.",
        needs_review=True,
        draft_reply="Şikâyetinizi aldık, ilgili birime iletiyoruz.",
        email_subject="Moda Caddesi çöp toplama sorunu",
        email_body="Moda Caddesi'nde çöpler 3 gündür alınmıyor. Gereğini rica ederiz.",
        evidence_asset_ids=[a.id for a in evidence],
        **kw,
    )
    db.add(c)
    await db.commit()
    return c, m, conv


async def _authority(db, ctx, **kw) -> Authority:
    a = Authority(
        name="Kadıköy Belediyesi Temizlik İşleri",
        email=f"temizlik-{uuid.uuid4().hex[:6]}@kadikoy.example",
        categories=["Temizlik ve çöp"],
        province_id=34,
        district_id=ctx["kadikoy"].id,
        **kw,
    )
    db.add(a)
    await db.commit()
    return a


@pytest.fixture
async def status_template(db):
    """Seed dosyasındaki sikayet_durumu şablonu; mock modda olduğu gibi onaylı kabul edilir."""
    import json
    from importlib import resources

    from app.models import Template
    from app.models.enums import TemplateStatus

    data = json.loads(resources.files("app.seed").joinpath("data", "templates.json").read_text("utf-8"))
    t = next(x for x in data if x["name"] == "sikayet_durumu")
    existing = (
        await db.execute(select(Template).where(Template.name == "sikayet_durumu", Template.language == "tr"))
    ).scalar_one_or_none()
    if existing is None:
        existing = Template(
            name=t["name"], language="tr", category=t["category"], kind=t["kind"],
            parameter_format=t["parameter_format"], components=t["components"],
            variable_mapping=t["variable_mapping"], status=TemplateStatus.APPROVED,
        )  # fmt: skip
        db.add(existing)
        await db.commit()
    return existing


def _forward_body(a: Authority, **kw) -> dict:
    return {
        "authority_id": str(a.id),
        "subject": "Moda Caddesi çöp toplama sorunu",
        "body": "Moda Caddesi'nde çöpler 3 gündür alınmıyor. Gereğini rica ederiz.",
        "include_identity": False,
        "identity_consent_confirmed": False,
    } | kw


async def _audit(db, action: str, entity_id) -> list:
    from app.models import AuditLog

    return list(
        (
            await db.execute(select(AuditLog).where(AuditLog.action == action, AuditLog.entity_id == str(entity_id)))
        ).scalars()
    )


async def test_forward_sends_email_without_identity_by_default(client, ctx, db, mock_mailer, mock_client):
    c, m, _ = await _complaint(db, ctx)
    a = await _authority(db, ctx)
    before = len(mock_client.sent)
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(a), headers=auth(ctx["tokens"]["ilce_kad"]))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "FORWARDED" and r.json()["warning"] is None
    assert len(mock_mailer.outbox) == 1
    mail = mock_mailer.outbox[0]
    assert mail["to"] == a.email
    assert mail["subject"] == "Moda Caddesi çöp toplama sorunu"
    assert m.full_name not in mail["body"] and m.phone not in mail["body"] and m.phone[2:] not in mail["body"]
    assert str(c.id) not in mail["body"]
    assert "Zafer Partisi Bakırköy" in mail["body"]
    assert len(mail["attachments"]) == 1
    fname, data, mime = mail["attachments"][0]
    assert mime == "image/png" and data == _png_bytes() and fname == "foto.png"
    db.expunge_all()
    got = await db.get(Complaint, c.id)
    assert got.status == ComplaintStatus.FORWARDED and got.forwarded_at is not None and got.authority_id == a.id
    logs = await _audit(db, "complaint.forward", c.id)
    assert len(logs) == 1 and logs[0].after["authority_id"] == str(a.id) and logs[0].after["attachments"] == 1
    # vatandaşa "iletildi" haberi (pencere açık → düz metin)
    texts = [p["text"]["body"] for p in mock_client.sent[before:] if p.get("type") == "text"]
    assert len(texts) == 1 and "ilgili kuruma iletildi" in texts[0]


async def test_forward_with_identity_requires_consent_flag(client, ctx, db, mock_mailer):
    c, m, _ = await _complaint(db, ctx, name="Hatice Demirtaş")
    a = await _authority(db, ctx)
    h = auth(ctx["tokens"]["ilce_kad"])
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(a, include_identity=True), headers=h)
    assert r.status_code == 422
    assert mock_mailer.outbox == []
    r = await client.post(
        f"{CURL}/{c.id}/forward",
        json=_forward_body(a, include_identity=True, identity_consent_confirmed=True),
        headers=h,
    )
    assert r.status_code == 200, r.text
    assert "Hatice Demirtaş" in mock_mailer.outbox[0]["body"]
    assert m.phone in mock_mailer.outbox[0]["body"]


async def test_forward_rejects_inactive_or_out_of_scope_authority(client, ctx, db, mock_mailer):
    c, _, _ = await _complaint(db, ctx)
    h = auth(ctx["tokens"]["ilce_kad"])
    passive = await _authority(db, ctx, is_active=False)
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(passive), headers=h)
    assert r.status_code == 422
    far = Authority(name="Çankaya", email="c@cankaya.example", province_id=6, district_id=ctx["cankaya"].id)
    db.add(far)
    await db.commit()
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(far), headers=h)
    assert r.status_code == 404
    assert mock_mailer.outbox == []


async def test_oversized_evidence_is_left_out_with_note(client, ctx, db, mock_mailer, monkeypatch):
    from app.services import complaints as svc

    c, _, _ = await _complaint(db, ctx, assets=3)
    a = await _authority(db, ctx)
    size = len(_png_bytes())
    monkeypatch.setattr(svc, "MAX_ATTACHMENT_BYTES", size * 2)
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(a), headers=auth(ctx["tokens"]["ilce_kad"]))
    assert r.status_code == 200, r.text
    mail = mock_mailer.outbox[0]
    assert len(mail["attachments"]) == 2
    assert "1 dosya boyut nedeniyle eklenmedi" in mail["body"]


async def test_status_change_notifies_citizen_inside_and_outside_window(client, ctx, db, mock_client, status_template):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    c, m, _ = await _complaint(db, ctx)
    h = auth(ctx["tokens"]["ilce_kad"])
    before = len(mock_client.sent)
    r = await client.patch(f"{CURL}/{c.id}", json={"status": "REPLIED"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "REPLIED" and r.json()["warning"] is None
    sent = mock_client.sent[before:]
    assert len(sent) == 1 and sent[0]["type"] == "text" and "kurumdan cevap alındı" in sent[0]["text"]["body"]
    assert len(await _audit(db, "complaint.update", c.id)) == 1

    # pencere kapalı, opt-in yok → sikayet_durumu şablonu (transactional)
    await db.execute(
        update(Member).where(Member.id == m.id).values(last_inbound_at=datetime.now(UTC) - timedelta(days=3))
    )
    await db.commit()
    before = len(mock_client.sent)
    r = await client.patch(f"{CURL}/{c.id}", json={"status": "RESOLVED"}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["warning"] is None
    sent = mock_client.sent[before:]
    assert len(sent) == 1 and sent[0]["type"] == "template"
    assert sent[0]["template"]["name"] == "sikayet_durumu"
    assert "çözüldü olarak işaretlendi" in str(sent[0]["template"])
    from app.models import AuditLog

    logs = list(
        (
            await db.execute(
                select(AuditLog).where(
                    AuditLog.action == "message.transactional_template",
                    AuditLog.after["member_id"].astext == str(m.id),
                )
            )
        ).scalars()
    )
    assert len(logs) == 1 and logs[0].after["reason"] == "complaint_status"
    db.expunge_all()
    assert (await db.get(Complaint, c.id)).resolved_at is not None

    # CLOSED için haber gönderilmez
    before = len(mock_client.sent)
    r = await client.patch(f"{CURL}/{c.id}", json={"status": "CLOSED"}, headers=h)
    assert r.status_code == 200 and mock_client.sent[before:] == []


async def test_status_notice_failure_keeps_status_and_warns(client, ctx, db, mock_client, monkeypatch):
    from app.whatsapp.errors import WhatsAppError

    c, _, _ = await _complaint(db, ctx)

    async def boom(payload):
        raise WhatsAppError("bağlantı yok")

    monkeypatch.setattr(mock_client, "send_message", boom)
    r = await client.patch(f"{CURL}/{c.id}", json={"status": "RESOLVED"}, headers=auth(ctx["tokens"]["ilce_kad"]))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "RESOLVED" and r.json()["warning"]
    db.expunge_all()
    assert (await db.get(Complaint, c.id)).status == ComplaintStatus.RESOLVED
    logs = await _audit(db, "complaint.update", c.id)
    assert logs and "citizen_notice_error" in logs[0].after


async def test_transactional_rejects_marketing_template(db):
    import pytest as _pt

    from app.models import Template
    from app.models.enums import TemplateStatus
    from app.services.messaging import send_template
    from app.whatsapp.client import MockClient
    from app.whatsapp.errors import WhatsAppError

    m = Member(full_name="Üye", search_key="uye-tr", phone=rand_phone(), opt_in_status=False)
    t = Template(
        name=f"pazarlama_{uuid.uuid4().hex[:6]}", language="tr", category="MARKETING", kind="TEXT",
        parameter_format="NAMED", components=[{"type": "BODY", "text": "Merhaba"}], status=TemplateStatus.APPROVED,
    )  # fmt: skip
    db.add_all([m, t])
    await db.commit()
    from app.core.config import get_settings

    with _pt.raises(WhatsAppError, match="UTILITY"):
        await send_template(db, MockClient(get_settings()), m, t, transactional=True)


async def test_reply_sends_draft_and_clears_review(client, ctx, db, mock_client):
    from datetime import UTC, datetime, timedelta

    from sqlalchemy import update

    c, m, _ = await _complaint(db, ctx)
    h = auth(ctx["tokens"]["ilce_kad"])
    before = len(mock_client.sent)
    r = await client.post(f"{CURL}/{c.id}/reply", json={"text": "Şikâyetinizi aldık, takip ediyoruz."}, headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["needs_review"] is False
    assert [p["text"]["body"] for p in mock_client.sent[before:]] == ["Şikâyetinizi aldık, takip ediyoruz."]
    assert len(await _audit(db, "complaint.reply", c.id)) == 1
    # pencere kapalıysa 409
    await db.execute(
        update(Member).where(Member.id == m.id).values(last_inbound_at=datetime.now(UTC) - timedelta(days=2))
    )
    await db.commit()
    r = await client.post(f"{CURL}/{c.id}/reply", json={"text": "Tekrar"}, headers=h)
    assert r.status_code == 409
    assert "24 saatlik" in r.json()["detail"]["message"]


async def test_list_filters_and_summary(client, ctx, db):
    c, _, _ = await _complaint(db, ctx)
    h = auth(ctx["tokens"]["ilce_kad"])
    r = await client.get(CURL, params={"needs_review": "true", "category": "Temizlik ve çöp"}, headers=h)
    assert r.status_code == 200, r.text
    ids = [x["id"] for x in r.json()["items"]]
    assert str(c.id) in ids
    assert all(x["needs_review"] for x in r.json()["items"])
    r = await client.get(CURL, params={"status": "RESOLVED"}, headers=h)
    assert str(c.id) not in [x["id"] for x in r.json()["items"]]
    s = await client.get(f"{CURL}/summary", headers=h)
    assert s.status_code == 200 and s.json()["needs_review"] >= 1
    d = await client.get(f"{CURL}/{c.id}", headers=h)
    assert d.status_code == 200
    assert len(d.json()["evidence"]) == 1 and d.json()["evidence"][0]["mime_type"] == "image/png"
    # başka ilçenin yöneticisi göremez
    usk = await get_district(db, "Üsküdar")
    from tests.conftest import login, make_user

    other = await make_user(db, UserRole.DISTRICT_ADMIN, province_id=34, district_id=usk.id)
    ot = await login(client, other.email)
    assert (await client.get(f"{CURL}/{c.id}", headers=auth(ot))).status_code == 404


async def test_volunteer_sees_only_assigned_and_cannot_forward(client, ctx, db, mock_mailer):
    vol = ctx["users"]["gonullu"]
    mine, _, _ = await _complaint(db, ctx, assigned_user_id=vol.id)
    other, _, _ = await _complaint(db, ctx)
    a = await _authority(db, ctx)
    h = auth(ctx["tokens"]["gonullu"])
    r = await client.get(CURL, headers=h)
    assert r.status_code == 200
    ids = {x["id"] for x in r.json()["items"]}
    assert str(mine.id) in ids and str(other.id) not in ids
    assert (await client.get(f"{CURL}/{other.id}", headers=h)).status_code == 404
    assert (await client.get(f"{CURL}/{mine.id}", headers=h)).status_code == 200
    r = await client.post(f"{CURL}/{mine.id}/forward", json=_forward_body(a), headers=h)
    assert r.status_code == 403
    r = await client.patch(f"{CURL}/{mine.id}", json={"status": "RESOLVED"}, headers=h)
    assert r.status_code == 403
    assert mock_mailer.outbox == []


async def test_smtp_failure_keeps_status_and_returns_502(client, ctx, db):
    from app.services.mailer import MailerError, set_mailer

    class Broken:
        async def send(self, **kw):
            raise MailerError("SMTP sunucusuna bağlanılamadı.")

    set_mailer(Broken())
    c, _, _ = await _complaint(db, ctx)
    a = await _authority(db, ctx)
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(a), headers=auth(ctx["tokens"]["ilce_kad"]))
    assert r.status_code == 502
    assert r.json()["detail"] == "E-posta gönderilemedi: SMTP sunucusuna bağlanılamadı."
    db.expunge_all()
    got = await db.get(Complaint, c.id)
    assert got.status == ComplaintStatus.NEW and got.forwarded_at is None
    assert await _audit(db, "complaint.forward", c.id) == []


async def test_assigned_volunteer_reads_complaint_conversation_and_evidence(client, ctx, db):
    """Şikâyet ataması, o şikâyetin konuşmasını ve kanıt dosyalarını OKUMA izni verir; başka hak vermez."""
    from app.models import Message
    from app.models.enums import MessageDirection, MessageStatus, MessageType

    vol = ctx["users"]["gonullu"]
    mine, m, conv = await _complaint(db, ctx, assigned_user_id=vol.id)
    other, m2, conv2 = await _complaint(db, ctx)
    # konuşmadaki fotoğraf mesajı (kanıt listesinde olmayan ayrı bir dosya)
    extra = await _evidence(db, _png_bytes("blue"))
    db.add(
        Message(
            conversation_id=conv.id, member_id=m.id, direction=MessageDirection.INBOUND, type=MessageType.IMAGE,
            content={"media_id": "x", "asset_id": str(extra.id)}, status=MessageStatus.RECEIVED,
        )
    )  # fmt: skip
    await db.commit()
    h = auth(ctx["tokens"]["gonullu"])

    r = await client.get(f"/api/v1/inbox/conversations/{conv.id}", headers=h)
    assert r.status_code == 200, r.text
    assert any(x["content"].get("asset_id") == str(extra.id) for x in r.json()["messages"])
    assert (await client.get(f"/api/v1/media/{mine.evidence_asset_ids[0]}/file", headers=h)).status_code == 200
    assert (await client.get(f"/api/v1/media/{extra.id}/file", headers=h)).status_code == 200

    # atanmamış şikâyetin konuşması ve kanıtı görünmez
    assert (await client.get(f"/api/v1/inbox/conversations/{conv2.id}", headers=h)).status_code == 404
    assert (await client.get(f"/api/v1/media/{other.evidence_asset_ids[0]}/file", headers=h)).status_code == 404

    # okuma dışında hak gelmez
    r = await client.post(f"/api/v1/inbox/conversations/{conv.id}/reply", json={"text": "x"}, headers=h)
    assert r.status_code == 404
    r = await client.post(f"/api/v1/inbox/conversations/{conv.id}/notes", json={"body": "x"}, headers=h)
    assert r.status_code == 404
    r = await client.post(f"/api/v1/inbox/conversations/{conv.id}/resolve", headers=h)
    assert r.status_code == 404
    # konuşma listesinde de görünmez (scope_query genişlemedi)
    r = await client.get("/api/v1/inbox/conversations", headers=h)
    assert str(conv.id) not in {x["id"] for x in r.json()["items"]}


async def test_forward_without_smtp_on_real_line_is_503(client, ctx, db, mock_mailer, monkeypatch):
    from app.core.config import get_settings

    c, _, _ = await _complaint(db, ctx)
    a = await _authority(db, ctx)
    monkeypatch.setattr(get_settings(), "whatsapp_mock_mode", False)
    monkeypatch.setattr(get_settings(), "smtp_host", None)
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(a), headers=auth(ctx["tokens"]["ilce_kad"]))
    assert r.status_code == 503
    assert r.json()["detail"] == "E-posta (SMTP) yapılandırılmamış; şikâyet iletilemedi."
    assert mock_mailer.outbox == []
    db.expunge_all()
    got = await db.get(Complaint, c.id)
    assert got.status == ComplaintStatus.NEW and got.forwarded_at is None and got.authority_id is None
    assert await _audit(db, "complaint.forward", c.id) == []


async def test_forward_requires_authority_covering_complaint_region(client, ctx, db, mock_mailer):
    c, _, _ = await _complaint(db, ctx)
    usk = await get_district(db, "Üsküdar")
    h = auth(ctx["tokens"]["il_ist"])  # il yöneticisi Üsküdar merciini görebilir
    other = Authority(name="Üsküdar Belediyesi", email="u@uskudar.example", province_id=34, district_id=usk.id)
    province = Authority(name="İstanbul Valiliği", email="v@istanbul.example", province_id=34)
    general = Authority(name="Genel Mercii", email="g@genel.example")
    db.add_all([other, province, general])
    await db.commit()
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(other), headers=h)
    assert r.status_code == 422
    assert r.json()["detail"] == "Bu mercii şikâyetin bölgesini kapsamıyor."
    assert mock_mailer.outbox == []
    r = await client.post(f"{CURL}/{c.id}/forward", json=_forward_body(province), headers=h)
    assert r.status_code == 200, r.text
    c2, _, _ = await _complaint(db, ctx)
    r = await client.post(f"{CURL}/{c2.id}/forward", json=_forward_body(general), headers=h)
    assert r.status_code == 200, r.text


async def test_forward_attachment_names_and_unreadable_note(client, ctx, db, mock_mailer):
    from pathlib import Path

    from app.core.config import get_settings
    from app.models import MediaAsset

    c, _, _ = await _complaint(db, ctx, assets=0)
    named = await _evidence(db, name="image-abc123")
    jpeg = await _evidence(db, _png_bytes("blue"), name="video-xyz")
    jpeg.mime_type = "image/jpeg"
    gone = await _evidence(db, uuid.uuid4().bytes, name="image-gone")  # benzersiz: başka testin dosyası silinmesin
    await db.flush()
    (Path(get_settings().media_root) / gone.storage_path).unlink()
    row = await db.get(Complaint, c.id)
    row.evidence_asset_ids = [named.id, jpeg.id, gone.id]
    await db.commit()
    a = await _authority(db, ctx)
    body = _forward_body(a, include_identity=True, identity_consent_confirmed=True)
    r = await client.post(f"{CURL}/{c.id}/forward", json=body, headers=auth(ctx["tokens"]["ilce_kad"]))
    assert r.status_code == 200, r.text
    mail = mock_mailer.outbox[0]
    assert [f for f, _, _ in mail["attachments"]] == ["image-abc123.png", "video-xyz.jpg"]
    assert "1 dosya okunamadığı için eklenmedi" in mail["body"]
    log = (await _audit(db, "complaint.forward", c.id))[0]
    assert log.after["include_identity"] is True and log.after["identity_consent_confirmed"] is True
    assert log.after["unreadable_files"] == 1
    assert isinstance(await db.get(MediaAsset, gone.id), MediaAsset)


def test_attachment_filename_extension():
    from app.services.complaints import attachment_filename

    assert attachment_filename("image-1", "image/jpeg", 1) == "image-1.jpg"
    assert attachment_filename("video-1", "video/mp4", 1) == "video-1.mp4"
    assert attachment_filename("video-2", "video/3gpp", 1) == "video-2.3gp"
    assert attachment_filename("foto.png", "image/png", 1) == "foto.png"
    assert attachment_filename(None, "image/png", 3) == "kanit-3.png"
    assert attachment_filename("belge", "application/octet-stream", 1) == "belge"


async def test_complaint_reply_stops_bot_and_assigns_conversation(client, ctx, db, mock_client):
    from app.models import Flow, FlowRun
    from app.models.enums import ConversationStatus, FlowRunStatus

    c, m, conv = await _complaint(db, ctx)
    flow = Flow(key=f"test-{uuid.uuid4().hex[:8]}", name="Test akışı")
    db.add(flow)
    await db.flush()
    run = FlowRun(flow_id=flow.id, flow_version=1, member_id=m.id, conversation_id=conv.id,
                  status=FlowRunStatus.WAITING_INPUT)  # fmt: skip
    db.add(run)
    await db.commit()
    r = await client.post(
        f"{CURL}/{c.id}/reply", json={"text": "Takip ediyoruz."}, headers=auth(ctx["tokens"]["ilce_kad"])
    )
    assert r.status_code == 200, r.text
    db.expunge_all()
    got = await db.get(Conversation, conv.id)
    assert got.bot_active is False
    assert got.assigned_user_id == ctx["users"]["ilce_kad"].id and got.status == ConversationStatus.ASSIGNED
    assert (await db.get(FlowRun, run.id)).status == FlowRunStatus.HANDED_OFF

    # zaten atanmış konuşmanın sahibi değişmez
    c2, _, conv2 = await _complaint(db, ctx)
    conv2 = await db.get(Conversation, conv2.id)
    conv2.assigned_user_id = ctx["users"]["il_ist"].id
    await db.commit()
    r = await client.post(f"{CURL}/{c2.id}/reply", json={"text": "Tamam."}, headers=auth(ctx["tokens"]["ilce_kad"]))
    assert r.status_code == 200, r.text
    db.expunge_all()
    got2 = await db.get(Conversation, conv2.id)
    assert got2.bot_active is False and got2.assigned_user_id == ctx["users"]["il_ist"].id


async def test_assigned_evidence_respects_super_admin_2fa_rule(client, ctx, db, monkeypatch):
    from app.core.config import get_settings

    sup = ctx["users"]["super"]
    c, _, _ = await _complaint(db, ctx, assigned_user_id=sup.id)
    h = auth(ctx["tokens"]["super"])
    url = f"/api/v1/media/{c.evidence_asset_ids[0]}/file"
    assert (await client.get(url, headers=h)).status_code == 200
    monkeypatch.setattr(get_settings(), "require_2fa_for_super_admin", True)
    assert (await client.get(url, headers=h)).status_code == 404


async def test_kvkk_export_and_erasure_cover_complaints_and_media(client, ctx, db):
    from pathlib import Path

    from app.core.config import get_settings
    from app.models import MediaAsset, Message
    from app.models.enums import MessageDirection, MessageStatus, MessageType

    c, m, conv = await _complaint(db, ctx, assets=1, location_text="Moda Caddesi No: 5")
    own = await _evidence(db, uuid.uuid4().bytes)
    shared = await _evidence(db, uuid.uuid4().bytes)
    _, m2, conv2 = await _complaint(db, ctx, name="Başka Kişi", assets=0)
    for member, cv, asset in ((m, conv, own), (m, conv, shared), (m2, conv2, shared)):
        db.add(
            Message(
                conversation_id=cv.id, member_id=member.id, direction=MessageDirection.INBOUND,
                type=MessageType.IMAGE, content={"media_id": "x", "asset_id": str(asset.id)},
                status=MessageStatus.RECEIVED,
            )
        )  # fmt: skip
    await db.commit()
    evidence_id = c.evidence_asset_ids[0]
    root = Path(get_settings().media_root)
    paths = {a: root / (await db.get(MediaAsset, a)).storage_path for a in (evidence_id, own.id, shared.id)}
    h = auth(ctx["tokens"]["il_ist"])

    e = await client.get(f"/api/v1/members/{m.id}/kvkk-export", headers=h)
    assert e.status_code == 200, e.text
    [exp] = e.json()["complaints"]
    assert exp["category"] == "Temizlik ve çöp" and exp["status"] == "NEW" and exp["neighborhood"] == "Caferağa"
    assert exp["summary"] == c.summary and exp["location_text"] == "Moda Caddesi No: 5"
    assert exp["created_at"] and "forwarded_at" in exp and "resolved_at" in exp and exp["evidence_files"] == 1

    r = await client.post(
        f"/api/v1/members/{m.id}/anonymize", json={"confirm": True, "reason": "KVKK başvurusu"}, headers=h
    )
    assert r.status_code == 204, r.text
    db.expunge_all()
    got = await db.get(Complaint, c.id)
    assert got.summary == "[KVKK kapsamında silindi]" and got.evidence_asset_ids == []
    assert got.location_text is None and got.draft_reply is None and got.neighborhood is None
    assert got.email_subject is None and got.email_body is None
    # yalnızca bu üyeye ait gelen dosyalar silinir; başka üyenin de gönderdiği dosya kalır
    assert await db.get(MediaAsset, evidence_id) is None and not paths[evidence_id].exists()
    assert await db.get(MediaAsset, own.id) is None and not paths[own.id].exists()
    assert await db.get(MediaAsset, shared.id) is not None and paths[shared.id].exists()
