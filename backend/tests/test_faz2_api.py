"""Faz 2 entegrasyon testleri: webhook, mesajlaşma (mock), simülatör, üye CRM, segment, içe/dışa aktarma, KVKK."""

from __future__ import annotations

import csv
import io
import json
import uuid

import pytest
from openpyxl import Workbook, load_workbook
from sqlalchemy import select

from app.core.config import get_settings
from app.models import AuditLog, ConsentEvent, Conversation, Member, Message, WebhookEvent
from app.models.enums import ConversationStatus, MessageDirection, MessageStatus, UserRole
from app.whatsapp import webhook_payloads as wp
from app.whatsapp.client import MockClient, set_whatsapp_client
from app.whatsapp.signature import sign
from tests.conftest import auth, get_district, login, make_user

WEBHOOK = "/api/v1/webhooks/whatsapp"


def rand_phone(suffix: str = "") -> str:
    base = f"90532{uuid.uuid4().int % 10**7:07d}"
    return base[: len(base) - len(suffix)] + suffix if suffix else base


@pytest.fixture(autouse=True)
def mock_client():
    client = MockClient(get_settings())
    set_whatsapp_client(client)
    yield client
    set_whatsapp_client(None)


async def post_signed(client, payload: dict, secret: str | None = None):
    body = json.dumps(payload).encode()
    sig = sign(body, secret or get_settings().webhook_app_secret)
    return await client.post(
        WEBHOOK, content=body, headers={"X-Hub-Signature-256": sig, "Content-Type": "application/json"}
    )


@pytest.fixture
async def ctx(db, client):
    kadikoy = await get_district(db, "Kadıköy")
    cankaya = await get_district(db, "Çankaya")
    users = {
        "super": await make_user(db, UserRole.SUPER_ADMIN),
        "il_ist": await make_user(db, UserRole.PROVINCE_ADMIN, province_id=34),
        "ilce_kad": await make_user(db, UserRole.DISTRICT_ADMIN, province_id=34, district_id=kadikoy.id),
        "gonullu": await make_user(db, UserRole.VOLUNTEER, province_id=34, district_id=kadikoy.id),
    }
    tokens = {k: await login(client, u.email) for k, u in users.items()}
    return {"users": users, "tokens": tokens, "kadikoy": kadikoy, "cankaya": cankaya}


async def create_member(client, token, **kw):
    body = {"full_name": "Deneme Üye", "phone": rand_phone()} | kw
    r = await client.post("/api/v1/members", json=body, headers=auth(token))
    assert r.status_code == 201, r.text
    return r.json()


# ------------------------------------------------------------------ webhook
async def test_webhook_verify(client):
    s = get_settings()
    ok = await client.get(
        WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": s.webhook_verify_token, "hub.challenge": "42"}
    )
    assert ok.status_code == 200 and ok.text == "42"
    bad = await client.get(WEBHOOK, params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "42"})
    assert bad.status_code == 403


async def test_webhook_signature_required(client):
    payload = wp.inbound_message(rand_phone(), text="Merhaba")
    body = json.dumps(payload).encode()
    assert (await client.post(WEBHOOK, content=body)).status_code == 401
    r = await client.post(WEBHOOK, content=body, headers={"X-Hub-Signature-256": sign(body, "yanlis-anahtar")})
    assert r.status_code == 401
    assert (await post_signed(client, payload)).status_code == 200


async def test_inbound_text_creates_member_conversation_and_is_idempotent(client, db):
    phone = rand_phone()
    payload = wp.inbound_message(phone, text="Bilgi almak istiyorum", profile_name="Yeni Kişi")
    r = await post_signed(client, payload)
    assert r.status_code == 200 and r.json()["messages"] == 1

    member = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one()
    assert member.opt_in_status is False  # yazmak rıza değildir
    assert member.last_inbound_at is not None
    msgs = (await db.execute(select(Message).where(Message.member_id == member.id))).scalars().all()
    assert len(msgs) == 1 and msgs[0].direction == MessageDirection.INBOUND
    assert msgs[0].content["text"] == "Bilgi almak istiyorum"
    assert (await db.execute(select(Conversation).where(Conversation.member_id == member.id))).scalar_one()

    # Meta aynı gövdeyi tekrar gönderir → yeniden işlenmez
    again = await post_signed(client, payload)
    assert again.json() == {"status": "duplicate"}
    # Farklı gövde, aynı wamid → mesaj tekrar yazılmaz
    payload2 = json.loads(json.dumps(payload))
    payload2["entry"][0]["id"] = "baska"
    r3 = await post_signed(client, payload2)
    assert r3.json()["duplicates"] == 1
    count = len((await db.execute(select(Message).where(Message.member_id == member.id))).scalars().all())
    assert count == 1
    assert (await db.execute(select(WebhookEvent).where(WebhookEvent.payload == payload))).scalar_one().processed_at


async def test_inbound_button_and_list_replies(client, db):
    phone = rand_phone()
    await post_signed(
        client, wp.inbound_message(phone, kind="button_reply", reply_id="gonullu_ol", reply_title="Gönüllü")
    )
    await post_signed(client, wp.inbound_message(phone, kind="list_reply", reply_id="egitim", reply_title="Eğitim"))
    await post_signed(client, wp.inbound_message(phone, kind="template_button", reply_title="Katılacağım"))
    member = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one()
    msgs = (
        (await db.execute(select(Message).where(Message.member_id == member.id).order_by(Message.created_at)))
        .scalars()
        .all()
    )
    payloads = [json.dumps(m.content, ensure_ascii=False) for m in msgs]
    assert "gonullu_ol" in payloads[0] and "egitim" in payloads[1] and "Katılacağım" in payloads[2]


# ------------------------------------------------------------------ gönderim + durumlar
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


async def test_template_validate_endpoint(client, ctx):
    t = ctx["tokens"]["super"]
    bad = TEXT_TEMPLATE | {"name": "Kötü İsim"}
    r = await client.post("/api/v1/templates/validate", json=bad, headers=auth(t))
    assert r.status_code == 200 and r.json()["ok"] is False
    r = await client.post("/api/v1/templates", json=bad, headers=auth(t))
    assert r.status_code == 422


async def test_send_template_consent_gate_and_status_lifecycle(client, db, ctx, mock_client):
    t = ctx["tokens"]["super"]
    tpl = await approved_template(client, t)
    m = await create_member(client, t, full_name="Ayşe Kaya", district_id=ctx["kadikoy"].id)

    send = {"member_id": m["id"], "template_id": tpl["id"], "values": {"yer": "Moda"}}
    r = await client.post("/api/v1/messages/template", json=send, headers=auth(t))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "NO_CONSENT"
    assert mock_client.sent == []

    rc = await client.post(
        f"/api/v1/members/{m['id']}/consent", json={"opt_in": True, "note": "Islak imzalı form"}, headers=auth(t)
    )
    assert rc.status_code == 200, rc.text
    r = await client.post("/api/v1/messages/template", json=send, headers=auth(t))
    assert r.status_code == 200, r.text
    msg = r.json()
    assert msg["status"] == "SENT" and msg["wamid"].startswith("wamid.MOCK.") and msg["is_mock"]
    sent = mock_client.sent[-1]["template"]
    assert sent["components"][0]["parameters"][0] == {"type": "text", "parameter_name": "uye_adi", "text": "Ayşe"}

    # Eksik sabit değer → 422
    r = await client.post("/api/v1/messages/template", json=send | {"values": {}}, headers=auth(t))
    assert r.status_code == 422

    # Simülatör: sent → delivered → read
    s = await client.post("/api/v1/simulator/status", json={"wamid": msg["wamid"], "lifecycle": True}, headers=auth(t))
    assert s.status_code == 200, s.text
    assert all(x["status_code"] == 200 for x in s.json()["webhook_responses"])
    row = (await db.execute(select(Message).where(Message.wamid == msg["wamid"]))).scalar_one()
    assert row.status == MessageStatus.READ and row.delivered_at and row.read_at

    # Geç gelen "delivered" durumu READ'i geri almaz
    await post_signed(client, wp.status_update(msg["wamid"], "delivered", m["phone"], timestamp=1))
    await db.refresh(row)
    assert row.status == MessageStatus.READ

    conv = await client.get(f"/api/v1/simulator/conversations/{m['id']}", headers=auth(t))
    assert conv.status_code == 200 and len(conv.json()["messages"]) == 1


async def test_send_failure_is_recorded(client, db, ctx):
    t = ctx["tokens"]["super"]
    tpl = await approved_template(client, t)
    m = await create_member(
        client, t, phone=rand_phone("9999"), district_id=ctx["kadikoy"].id, opt_in_status=True, consent_note="Form"
    )
    r = await client.post(
        "/api/v1/messages/template",
        json={"member_id": m["id"], "template_id": tpl["id"], "values": {"yer": "Moda"}},
        headers=auth(t),
    )
    assert r.status_code == 200
    assert r.json()["status"] == "FAILED" and r.json()["error"]["code"] == 131026


async def test_free_text_requires_service_window(client, ctx, mock_client):
    t = ctx["tokens"]["super"]
    m = await create_member(client, t, district_id=ctx["kadikoy"].id)
    body = {"member_id": m["id"], "text": "Merhaba, nasıl yardımcı olabiliriz?"}
    r = await client.post("/api/v1/messages/text", json=body, headers=auth(t))
    assert r.status_code == 409 and r.json()["detail"]["code"] == "WINDOW_CLOSED"

    sim = await client.post("/api/v1/simulator/inbound", json={"member_id": m["id"], "text": "Selam"}, headers=auth(t))
    assert sim.status_code == 200 and sim.json()["webhook_responses"][0]["status_code"] == 200
    r = await client.post("/api/v1/messages/text", json=body, headers=auth(t))
    assert r.status_code == 200, r.text
    assert mock_client.sent[-1]["text"]["body"] == body["text"]


# ------------------------------------------------------------------ üye CRM
async def test_member_crud_scope_and_masking(client, db, ctx):
    tk = ctx["tokens"]
    m = await create_member(client, tk["ilce_kad"], full_name="Mehmet Öz", membership_no=f"NO-{uuid.uuid4().hex[:6]}")
    assert m["district_id"] == ctx["kadikoy"].id  # ilçe yöneticisi kendi ilçesine zorlanır

    # Başka ile üye ekleyemez
    r = await client.post(
        "/api/v1/members",
        json={"full_name": "Ankaralı", "phone": rand_phone(), "district_id": ctx["cankaya"].id},
        headers=auth(tk["il_ist"]),
    )
    assert r.status_code == 403

    # Aynı telefon → 409
    r = await client.post(
        "/api/v1/members", json={"full_name": "Kopya", "phone": m["phone"]}, headers=auth(tk["super"])
    )
    assert r.status_code == 409

    # Gönüllü: yalnızca kendisine atanmış konuşmanın üyesini görür; telefon maskeli, üyelik no gizli
    assert (await client.get(f"/api/v1/members/{m['id']}", headers=auth(tk["gonullu"]))).status_code == 404
    db.add(
        Conversation(
            member_id=uuid.UUID(m["id"]),
            province_id=34,
            district_id=ctx["kadikoy"].id,
            status=ConversationStatus.ASSIGNED,
            assigned_user_id=ctx["users"]["gonullu"].id,
        )
    )
    await db.commit()
    g = await client.get(f"/api/v1/members/{m['id']}", headers=auth(tk["gonullu"]))
    assert g.status_code == 200
    assert g.json()["phone"] != m["phone"] and "*" in g.json()["phone"] and g.json()["membership_no"] is None
    views = (
        (await db.execute(select(AuditLog).where(AuditLog.action == "member.view", AuditLog.entity_id == m["id"])))
        .scalars()
        .all()
    )
    assert views

    # Rıza açma notsuz → 422; rıza olayları değişmez kayıt
    r = await client.post(
        "/api/v1/members",
        json={"full_name": "X Y", "phone": rand_phone(), "opt_in_status": True},
        headers=auth(tk["super"]),
    )
    assert r.status_code == 422
    await client.post(
        f"/api/v1/members/{m['id']}/consent", json={"opt_in": True, "note": "Form"}, headers=auth(tk["super"])
    )
    await client.post(
        f"/api/v1/members/{m['id']}/consent", json={"opt_in": False, "note": "Telefonla"}, headers=auth(tk["super"])
    )
    events = (await db.execute(select(ConsentEvent).where(ConsentEvent.member_id == m["id"]))).scalars().all()
    assert [e.action.value for e in events] == ["OPT_IN", "OPT_OUT"]

    # Güncelle + etiket + sil
    r = await client.patch(
        f"/api/v1/members/{m['id']}", json={"role_title": "Mahalle Temsilcisi"}, headers=auth(tk["ilce_kad"])
    )
    assert r.status_code == 200 and r.json()["role_title"] == "Mahalle Temsilcisi"
    r = await client.post(
        f"/api/v1/members/{m['id']}/tags", json={"add": ["genclik"], "remove": []}, headers=auth(tk["ilce_kad"])
    )
    assert r.status_code == 200 and "genclik" in r.json()["tags"]
    assert (await client.delete(f"/api/v1/members/{m['id']}", headers=auth(tk["gonullu"]))).status_code == 403
    assert (await client.delete(f"/api/v1/members/{m['id']}", headers=auth(tk["il_ist"]))).status_code == 204
    assert (await client.get(f"/api/v1/members/{m['id']}", headers=auth(tk["il_ist"]))).status_code == 404


async def test_member_list_filters_and_segments(client, ctx):
    t = ctx["tokens"]["super"]
    tag = f"seg_{uuid.uuid4().hex[:6]}"
    a = await create_member(
        client,
        t,
        full_name="Şule Işık",
        tags=[tag, "kadin"],
        interests=["eğitim"],
        district_id=ctx["kadikoy"].id,
        opt_in_status=True,
        consent_note="Form",
    )
    await create_member(client, t, full_name="Ali Çelik", tags=[tag], district_id=ctx["cankaya"].id)

    r = await client.get("/api/v1/members", params={"tags_any": tag}, headers=auth(t))
    assert r.json()["total"] == 2
    r = await client.get("/api/v1/members", params={"tags_all": [tag, "kadin"]}, headers=auth(t))
    assert [x["id"] for x in r.json()["items"]] == [a["id"]]
    r = await client.get("/api/v1/members", params={"tags_any": tag, "q": "şule ışık"}, headers=auth(t))
    assert r.json()["total"] == 1
    r = await client.get("/api/v1/members", params={"q": a["phone"][-7:]}, headers=auth(t))
    assert any(x["id"] == a["id"] for x in r.json()["items"])
    r = await client.get("/api/v1/members", params={"tags_any": tag, "province_ids": 6}, headers=auth(t))
    assert r.json()["total"] == 1

    # İl yöneticisi (İstanbul) aynı filtrede yalnızca kendi ilini görür
    r = await client.get("/api/v1/members", params={"tags_any": tag}, headers=auth(ctx["tokens"]["il_ist"]))
    assert r.json()["total"] == 1

    p = await client.post("/api/v1/segments/preview", json={"tags_any": [tag]}, headers=auth(t))
    assert p.status_code == 200 and p.json()["total"] == 2 and p.json()["opted_in"] == 1
    s = await client.post(
        "/api/v1/segments", json={"name": "Kadın kolları", "filters": {"tags_all": [tag, "kadin"]}}, headers=auth(t)
    )
    assert s.status_code == 201, s.text
    sp = await client.get(f"/api/v1/segments/{s.json()['id']}/preview", headers=auth(t))
    assert sp.json()["total"] == 1


# ------------------------------------------------------------------ içe / dışa aktarma
def _csv(rows: list[list[str]]) -> bytes:
    buf = io.StringIO()
    csv.writer(buf, delimiter=";").writerows(rows)
    return buf.getvalue().encode("utf-8-sig")


async def test_csv_import_with_duplicates_errors_and_scope(client, db, ctx):
    t = ctx["tokens"]["il_ist"]
    tag = f"imp_{uuid.uuid4().hex[:6]}"
    existing = await create_member(
        client, ctx["tokens"]["super"], full_name="Kayıtlı Kişi", district_id=ctx["kadikoy"].id
    )
    p1, p2 = rand_phone(), rand_phone()
    data = _csv(
        [
            ["Ad Soyad", "Telefon", "İl", "İlçe", "Etiketler", "Açık Rıza", "Üyelik Tarihi"],
            ["Zeynep Güneş", "0" + p1[2:], "İstanbul", "Kadıköy", f"{tag}; genclik", "evet", "01.02.2024"],
            ["Can Ünal", "+" + p2, "", "Üsküdar", tag, "hayır", ""],
            ["Kopya Satır", p1, "İstanbul", "Kadıköy", tag, "", ""],
            ["Hatalı Tel", "12345", "İstanbul", "", tag, "", ""],
            ["Ankaralı", rand_phone(), "Ankara", "Çankaya", tag, "", ""],
            ["Kayıtlı Kişi", existing["phone"], "İstanbul", "Kadıköy", tag, "", ""],
            ["", "", "", "", "", "", ""],
        ]
    )
    r = await client.post(
        "/api/v1/members/import",
        files={"file": ("uyeler.csv", data, "text/csv")},
        data={"on_duplicate": "skip"},
        headers=auth(t),
    )
    assert r.status_code == 201, r.text
    job = r.json()
    assert (job["total_rows"], job["inserted"], job["duplicates"], job["failed"]) == (6, 2, 2, 2)
    types = sorted(e["type"] for e in job["error_rows"])
    assert types == ["duplicate_existing", "duplicate_in_file", "invalid", "invalid"]

    z = (await db.execute(select(Member).where(Member.phone == p1))).scalar_one()
    assert z.opt_in_status and z.tags == [tag, "genclik"] and z.membership_date.isoformat() == "2024-02-01"
    ev = (await db.execute(select(ConsentEvent).where(ConsentEvent.member_id == z.id))).scalar_one()
    assert ev.source == "import" and ev.evidence["import_job_id"] == job["id"]
    c = (await db.execute(select(Member).where(Member.phone == p2))).scalar_one()
    assert c.province_id == 34 and not c.opt_in_status

    err = await client.get(f"/api/v1/import-jobs/{job['id']}/errors.csv", headers=auth(t))
    assert err.status_code == 200 and err.content.startswith(b"\xef\xbb\xbf")
    assert "Hatalı Tel" in err.content.decode("utf-8-sig")
    assert (
        await client.get(f"/api/v1/import-jobs/{job['id']}", headers=auth(ctx["tokens"]["ilce_kad"]))
    ).status_code == 404
    audit = (
        await db.execute(select(AuditLog).where(AuditLog.action == "member.import", AuditLog.entity_id == job["id"]))
    ).scalar_one()
    assert audit.after["inserted"] == 2

    # update modu: kayıtlı kişi güncellenir, etiket eklenir
    upd = _csv([["ad_soyad", "telefon", "etiketler"], ["Kayıtlı Kişi Yeni", existing["phone"], tag]])
    r = await client.post(
        "/api/v1/members/import",
        files={"file": ("u.csv", upd, "text/csv")},
        data={"on_duplicate": "update"},
        headers=auth(t),
    )
    assert r.json()["updated"] == 1
    m = (await db.execute(select(Member).where(Member.phone == existing["phone"]))).scalar_one()
    await db.refresh(m)
    assert m.full_name == "Kayıtlı Kişi Yeni" and tag in m.tags


async def test_import_never_reopts_in_after_opt_out(client, db, ctx):
    t = ctx["tokens"]["super"]
    m = await create_member(client, t, district_id=ctx["kadikoy"].id, opt_in_status=True, consent_note="Form")
    await client.post(
        f"/api/v1/members/{m['id']}/consent", json={"opt_in": False, "note": "DURDUR yazdı"}, headers=auth(t)
    )
    data = _csv([["ad_soyad", "telefon", "acik_riza"], ["Deneme Üye", m["phone"], "evet"]])
    r = await client.post(
        "/api/v1/members/import",
        files={"file": ("u.csv", data, "text/csv")},
        data={"on_duplicate": "update"},
        headers=auth(t),
    )
    assert r.status_code == 201
    assert any(e["type"] == "warning" for e in r.json()["error_rows"])
    row = (await db.execute(select(Member).where(Member.id == uuid.UUID(m["id"])))).scalar_one()
    await db.refresh(row)
    assert row.opt_in_status is False


async def test_xlsx_import_and_bad_files(client, db, ctx):
    t = ctx["tokens"]["super"]
    phone = rand_phone()
    wb = Workbook()
    ws = wb.active
    ws.append(["AD SOYAD", "GSM", "İL", "İLÇE"])
    ws.append(["Excel Kişisi", int(phone), "Ankara", "Keçiören"])
    buf = io.BytesIO()
    wb.save(buf)
    r = await client.post(
        "/api/v1/members/import",
        files={"file": ("u.xlsx", buf.getvalue(), "application/octet-stream")},
        headers=auth(t),
    )
    assert r.status_code == 201, r.text
    assert r.json()["inserted"] == 1
    assert (await db.execute(select(Member).where(Member.phone == phone))).scalar_one().province_id == 6

    r = await client.post(
        "/api/v1/members/import", files={"file": ("x.csv", b"isim;yas\nA;3\n", "text/csv")}, headers=auth(t)
    )
    assert r.status_code == 422
    r = await client.post("/api/v1/members/import", files={"file": ("x.csv", b"", "text/csv")}, headers=auth(t))
    assert r.status_code == 422
    r = await client.post(
        "/api/v1/members/import", files={"file": ("x.csv", b"a", "text/csv")}, headers=auth(ctx["tokens"]["gonullu"])
    )
    assert r.status_code == 403


async def test_export_csv_xlsx_with_audit_and_injection_guard(client, db, ctx):
    t = ctx["tokens"]["super"]
    tag = f"exp_{uuid.uuid4().hex[:6]}"
    await create_member(client, t, full_name='=HYPERLINK("x")', tags=[tag], district_id=ctx["kadikoy"].id)
    await create_member(client, t, full_name="Gül Şahin", tags=[tag], district_id=ctx["cankaya"].id)

    r = await client.get("/api/v1/members/export", params={"tags_any": tag, "format": "csv"}, headers=auth(t))
    assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
    assert r.content.startswith(b"\xef\xbb\xbf")
    rows = list(csv.reader(io.StringIO(r.content.decode("utf-8-sig")), delimiter=";"))
    assert rows[0][:2] == ["ad_soyad", "telefon"] and len(rows) == 3
    names = {row[0] for row in rows[1:]}
    assert "Gül Şahin" in names and '\'=HYPERLINK("x")' in names

    x = await client.get("/api/v1/members/export", params={"tags_any": tag, "format": "xlsx"}, headers=auth(t))
    ws = load_workbook(io.BytesIO(x.content)).active
    assert ws.max_row == 3

    logs = (await db.execute(select(AuditLog).where(AuditLog.action == "member.export"))).scalars().all()
    assert any(lg.after["count"] == 2 and lg.after["filters"]["tags_any"] == [tag] for lg in logs)

    # Dışa aktarılan dosya tekrar içe alınabilir (aynı başlıklar)
    assert (await client.get("/api/v1/members/import-template", headers=auth(t))).status_code == 200
    assert (await client.get("/api/v1/members/export", headers=auth(ctx["tokens"]["gonullu"]))).status_code == 403


# ------------------------------------------------------------------ KVKK
async def test_kvkk_export_and_anonymize(client, db, ctx):
    t = ctx["tokens"]["il_ist"]
    m = await create_member(
        client, t, full_name="Silinecek Kişi", district_id=ctx["kadikoy"].id, opt_in_status=True, consent_note="Form"
    )
    await client.post(
        "/api/v1/simulator/inbound",
        json={"member_id": m["id"], "text": "Kişisel bilgim"},
        headers=auth(ctx["tokens"]["super"]),
    )

    e = await client.get(f"/api/v1/members/{m['id']}/kvkk-export", headers=auth(t))
    assert e.status_code == 200
    data = e.json()
    assert data["member"]["full_name"] == "Silinecek Kişi" and len(data["consent_events"]) == 1 and data["messages"]

    r = await client.post(
        f"/api/v1/members/{m['id']}/anonymize", json={"confirm": False, "reason": "Talep"}, headers=auth(t)
    )
    assert r.status_code == 400
    r = await client.post(
        f"/api/v1/members/{m['id']}/anonymize",
        json={"confirm": True, "reason": "KVKK md.11 başvurusu"},
        headers=auth(t),
    )
    assert r.status_code == 204, r.text
    row = (await db.execute(select(Member).where(Member.id == uuid.UUID(m["id"])))).scalar_one()
    await db.refresh(row)
    assert row.full_name == "Anonim Üye" and row.phone is None and row.anonymized_at and row.is_deleted
    msgs = (await db.execute(select(Message).where(Message.member_id == row.id))).scalars().all()
    assert msgs and all(msg.content == {"redacted": True} for msg in msgs)
    # Rıza geçmişi silinmez (ispat yükü)
    assert (await db.execute(select(ConsentEvent).where(ConsentEvent.member_id == row.id))).scalars().all()
    actions = {a.action for a in (await db.execute(select(AuditLog).where(AuditLog.entity_id == m["id"]))).scalars()}
    assert {"kvkk.export", "kvkk.erase"} <= actions
    assert (await client.get(f"/api/v1/members/{m['id']}", headers=auth(t))).status_code == 404


# ------------------------------------------------------------------ medya
async def test_media_upload(client, ctx):
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (1080, 1350), "blue").save(buf, "JPEG")
    t = ctx["tokens"]["super"]
    r = await client.post(
        "/api/v1/media",
        files={"file": ("afis.jpg", buf.getvalue(), "image/jpeg")},
        data={"for_template_example": "true"},
        headers=auth(t),
    )
    assert r.status_code == 201, r.text
    media = r.json()["media"]
    assert media["meta_media_id"].startswith("mock-media-") and media["meta_header_handle"].startswith("mock-handle-")
    f = await client.get(f"/api/v1/media/{media['id']}/file", headers=auth(t))
    assert f.status_code == 200 and f.headers["content-type"] == "image/jpeg"
    bad = await client.post("/api/v1/media", files={"file": ("x.gif", b"GIF89a....", "image/gif")}, headers=auth(t))
    assert bad.status_code == 422
