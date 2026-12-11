"""Faz 3: kampanya motoru (KVKK kapısı, hız sınırı, tekrar deneme), karar ağacı motoru, gelen kutusu."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from app.flows.engine import _compare, normalize
from app.flows.graph import Graph, validate_graph
from app.models import (
    AuditLog,
    CampaignRecipient,
    ConsentEvent,
    Conversation,
    District,
    Event,
    EventAttendance,
    FlowRun,
    Member,
    Notification,
    Province,
    Task,
    Template,
    VolunteerApplication,
)
from app.models.enums import (
    AttendanceStatus,
    FlowRunStatus,
    ParameterFormat,
    RecipientStatus,
    TemplateCategory,
    TemplateKind,
    TemplateStatus,
    UserRole,
)
from app.seed.runner import seed_flows
from app.services import campaigns as svc
from app.services.rate_limit import MemoryRateLimiter, Pacer
from app.utils.turkish import tr_sort_key
from app.whatsapp import webhook_payloads as wp
from app.whatsapp.client import MockClient
from app.whatsapp.errors import WhatsAppApiError
from tests.conftest import auth, login, make_user
from tests.helpers import approved_template, create_member, post_signed, rand_phone


# ================================================================== birim
def test_graph_validation_rules():
    ok = {
        "nodes": [
            {"id": "t", "type": "TRIGGER", "data": {}},
            {
                "id": "b",
                "type": "SEND_INTERACTIVE_BUTTONS",
                "data": {"body": "Soru?", "buttons": [{"id": "e", "title": "Evet"}]},
            },
            {
                "id": "c",
                "type": "CONDITION",
                "data": {"subject": "reply.id", "branches": [{"handle": "e", "value": "e"}]},
            },
            {"id": "s", "type": "SEND_TEXT", "data": {"text": "Tamam"}},
        ],
        "edges": [
            {"id": "1", "source": "t", "target": "b"},
            {"id": "2", "source": "b", "target": "c"},
            {"id": "3", "source": "c", "sourceHandle": "e", "target": "s"},
            {"id": "4", "source": "s", "target": "b"},  # butonlu soru döngüyü kırar → geçerli
        ],
    }
    errors, _ = validate_graph(ok)
    assert errors == []

    loop = {
        "nodes": [
            {"id": "t", "type": "TRIGGER", "data": {}},
            {"id": "a", "type": "SEND_TEXT", "data": {"text": "x", "label": "A"}},
            {"id": "b", "type": "ADD_TAG", "data": {"tags": ["x"], "label": "B"}},
        ],
        "edges": [
            {"id": "1", "source": "t", "target": "a"},
            {"id": "2", "source": "a", "target": "b"},
            {"id": "3", "source": "b", "target": "a"},
        ],
    }
    errors, _ = validate_graph(loop)
    assert any("döngü" in e for e in errors)

    bad = {
        "nodes": [
            {
                "id": "b",
                "type": "SEND_INTERACTIVE_BUTTONS",
                "data": {"body": "S", "buttons": [{"id": "x", "title": "Y" * 21}]},
            },
            {"id": "c", "type": "CONDITION", "data": {"subject": "reply.id", "branches": [{"handle": "a"}]}},
            {"id": "u", "type": "UPDATE_MEMBER_FIELD", "data": {"updates": {"phone": "1"}}},
            {"id": "z", "type": "UNKNOWN", "data": {}},
        ],
        "edges": [{"id": "1", "source": "c", "sourceHandle": "yok", "target": "u"}],
    }
    errors, _ = validate_graph(bad)
    joined = " ".join(errors)
    assert "TRIGGER" in joined and "20" in joined and "'yok'" in joined and "phone" in joined and "UNKNOWN" in joined


def test_graph_answer_exits():
    def graph(edges, data=None):
        return {
            "nodes": [
                {"id": "t", "type": "TRIGGER", "data": {}},
                {
                    "id": "q",
                    "type": "SEND_INTERACTIVE_BUTTONS",
                    "data": data
                    or {
                        "body": "Gelir misiniz?",
                        "buttons": [{"id": "e", "title": "Evet"}, {"id": "h", "title": "Hayır"}],
                    },
                },
                {"id": "a", "type": "SEND_TEXT", "data": {"text": "Görüşmek üzere"}},
                {"id": "b", "type": "END", "data": {}},
            ],
            "edges": [{"id": "0", "source": "t", "target": "q"}, *edges],
        }

    per_answer = [
        {"id": "1", "source": "q", "sourceHandle": "e", "target": "a"},
        {"id": "2", "source": "q", "sourceHandle": "default", "target": "b"},
    ]
    assert validate_graph(graph(per_answer))[0] == []
    assert validate_graph(graph([{"id": "1", "source": "q", "target": "a"}]))[0] == []  # eski biçim: tek bağlantı

    mixed = [{"id": "1", "source": "q", "target": "a"}, {"id": "2", "source": "q", "sourceHandle": "e", "target": "b"}]
    assert any("tek bağlantı" in e for e in validate_graph(graph(mixed))[0])
    unknown = [{"id": "1", "source": "q", "sourceHandle": "yok", "target": "a"}]
    assert any("'yok'" in e for e in validate_graph(graph(unknown))[0])
    dynamic = {"body": "İlçe?", "button": "Seç", "dynamic_rows": "provinces"}
    g = graph([{"id": "1", "source": "q", "sourceHandle": "34", "target": "a"}], dynamic)
    g["nodes"][1]["type"] = "SEND_LIST_MENU"
    assert any("otomatik listede" in e for e in validate_graph(g)[0])

    parsed = Graph.parse(graph(per_answer))
    assert parsed.next_after_reply("q", "e") == "a" and parsed.next_after_reply("q", "h") == "b"
    assert Graph.parse(graph([{"id": "1", "source": "q", "target": "a"}])).next_after_reply("q", "h") == "a"


def test_normalize_and_compare():
    assert normalize("  DURDUR! ") == "durdur"
    assert normalize("İPTAL") == "iptal"
    assert normalize("Gönüllü olmak İSTİYORUM.") == "gönüllü olmak istiyorum"
    assert _compare("equals", "Katılacağım", "KATILACAĞIM")
    assert _compare("in", "b", ["a", "b"]) and not _compare("in", "c", ["a"])
    assert _compare("exists", "x", None) and _compare("not_exists", "", None)
    assert _compare("contains", ["a", "b"], "a")


async def test_pacer_and_rate_limiter():
    t = [0.0]
    slept: list[float] = []

    async def fake_sleep(s: float) -> None:
        slept.append(s)
        t[0] += s

    pacer = Pacer(4, clock=lambda: t[0], sleep=fake_sleep)
    for _ in range(5):
        await pacer.wait()
    assert slept == pytest.approx([0.25] * 4)

    now = [100.2]

    async def adv(s: float) -> None:
        now[0] += s

    lim = MemoryRateLimiter(clock=lambda: now[0], sleep=adv)
    for _ in range(3):
        await lim.acquire("num", 2)
    assert lim.waits == 1 and int(now[0]) == 101


# ================================================================== kampanyalar
class FlakyClient(MockClient):
    """Belirli numaralarda ilk denemede Meta hız sınırı hatası (geçici) döndürür."""

    def __init__(self, settings, flaky: set[str]) -> None:
        super().__init__(settings)
        self.flaky = set(flaky)

    async def send_message(self, payload):
        to = payload.get("to")
        if to in self.flaky:
            self.flaky.discard(to)
            raise WhatsAppApiError("Hız sınırı", code=130429, status_code=429)
        return await super().send_message(payload)


@pytest.fixture
def dispatched():
    calls: list[uuid.UUID] = []
    svc.set_dispatcher(calls.append)
    yield calls
    svc.set_dispatcher(None)


async def no_sleep(_: float) -> None:
    return None


async def test_campaign_consent_gate_retry_and_report(client, db, ctx, sessionmaker_, dispatched):
    from app.core.config import get_settings

    tk = ctx["tokens"]
    tpl = await approved_template(client, tk["super"])
    tag = f"kmp_{uuid.uuid4().hex[:6]}"
    kad = ctx["kadikoy"].id

    def mk(**kw):
        return create_member(client, tk["super"], tags=[tag], district_id=kad, **kw)

    a = await mk(full_name="Ayşe Bir", opt_in_status=True, consent_note="Form")
    await mk(full_name="Berk İki", opt_in_status=True, consent_note="Form")
    c = await mk(full_name="Cem Üç", opt_in_status=True, consent_note="Form")
    await mk(full_name="Fail Dört", phone=rand_phone("9999"), opt_in_status=True, consent_note="Form")
    r = await mk(full_name="Retry Beş", opt_in_status=True, consent_note="Form")
    await mk(full_name="Rızasız Altı")
    await create_member(
        client, tk["super"], tags=[tag], district_id=ctx["cankaya"].id, opt_in_status=True, consent_note="Form"
    )

    h = auth(tk["ilce_kad"])
    body = {"name": "Kadıköy toplantı duyurusu", "template_id": tpl["id"], "filters": {"tags_any": [tag]}}
    cr = await client.post("/api/v1/campaigns", json=body, headers=h)
    assert cr.status_code == 201, cr.text
    cid = cr.json()["id"]
    assert cr.json()["district_id"] == kad

    aud = (await client.get(f"/api/v1/campaigns/{cid}/audience", headers=h)).json()
    assert aud["total"] == 6 and aud["eligible"] == 5 and aud["no_consent"] == 1  # Çankaya kapsam dışı
    assert any("yer" in e for e in aud["errors"])
    nr = await client.post(f"/api/v1/campaigns/{cid}/launch", headers=h)
    assert nr.status_code == 422 and nr.json()["detail"]["code"] == "NOT_READY"

    up = await client.put(f"/api/v1/campaigns/{cid}", json=body | {"variable_values": {"yer": "Moda"}}, headers=h)
    assert up.status_code == 200
    aud = (await client.get(f"/api/v1/campaigns/{cid}/audience", headers=h)).json()
    assert aud["errors"] == [] and aud["preview"]

    la = await client.post(f"/api/v1/campaigns/{cid}/launch", headers=h)
    assert la.status_code == 200, la.text
    assert la.json()["status"] == "RUNNING" and dispatched == [uuid.UUID(cid)]
    assert (await client.put(f"/api/v1/campaigns/{cid}", json=body, headers=h)).status_code == 409

    # Başlatmadan sonra rızasını geri alan üye gönderim anında atlanır
    await client.post(
        f"/api/v1/members/{c['id']}/consent", json={"opt_in": False, "note": "Telefonla"}, headers=auth(tk["super"])
    )

    flaky = FlakyClient(get_settings(), {r["phone"]})
    cid_uuid = uuid.UUID(cid)
    res = await svc.run_campaign(sessionmaker_, cid_uuid, client=flaky, limiter=MemoryRateLimiter(), sleep=no_sleep)
    assert (res.sent, res.failed, res.skipped, res.retry_scheduled) == (2, 1, 1, 1)
    assert res.retry_at is not None and not res.finished
    assert all(p["type"] == "template" for p in flaky.sent)

    later = datetime.now(UTC) + timedelta(minutes=10)
    res2 = await svc.run_campaign(
        sessionmaker_, cid_uuid, client=flaky, limiter=MemoryRateLimiter(), now=lambda: later, sleep=no_sleep
    )
    assert res2.sent == 1 and res2.finished

    st = (await client.get(f"/api/v1/campaigns/{cid}/stats", headers=h)).json()
    assert st["status"] == "COMPLETED"
    assert st["by_status"]["SENT"] == 3 and st["failed"] == 1 and st["skipped_no_consent"] == 2 and st["total"] == 6

    failed = (await client.get(f"/api/v1/campaigns/{cid}/recipients", params={"status": "FAILED"}, headers=h)).json()
    assert failed["total"] == 1 and failed["items"][0]["last_error"]["code"] == 131026

    rec_a = (
        await db.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.campaign_id == cid_uuid, CampaignRecipient.member_id == uuid.UUID(a["id"])
            )
        )
    ).scalar_one()
    rec_r = (
        await db.execute(
            select(CampaignRecipient).where(
                CampaignRecipient.campaign_id == cid_uuid, CampaignRecipient.member_id == uuid.UUID(r["id"])
            )
        )
    ).scalar_one()
    assert rec_r.attempts == 2 and rec_r.status == RecipientStatus.SENT

    # Teslim/okundu bildirimi alıcıya yansır
    await post_signed(client, wp.status_update(rec_a.wamid, "read", a["phone"]))
    st = (await client.get(f"/api/v1/campaigns/{cid}/stats", headers=h)).json()
    assert st["read"] == 1 and st["read_rate"] > 0

    logs = (
        (await db.execute(select(AuditLog).where(AuditLog.action == "campaign.send", AuditLog.entity_id == cid)))
        .scalars()
        .all()
    )
    assert logs and logs[0].after["audience"]["eligible"] == 5
    assert (await client.post(f"/api/v1/campaigns/{cid}/pause", headers=h)).status_code == 409
    # Başka ilçenin yöneticisi göremez
    usk_id = (await db.execute(select(District.id).where(District.name == "Üsküdar"))).scalar_one()
    usk = await make_user(db, UserRole.DISTRICT_ADMIN, province_id=34, district_id=usk_id)
    other = await login(client, usk.email)
    assert (await client.get(f"/api/v1/campaigns/{cid}", headers=auth(other))).status_code == 404


async def test_campaign_pause_resume_cancel_and_scheduling(client, db, ctx, sessionmaker_, dispatched, mock_client):
    tk = ctx["tokens"]
    tpl = await approved_template(client, tk["super"])
    tag = f"pz_{uuid.uuid4().hex[:6]}"
    for i in range(3):
        await create_member(
            client,
            tk["super"],
            full_name=f"Üye {i}",
            tags=[tag],
            district_id=ctx["kadikoy"].id,
            opt_in_status=True,
            consent_note="Form",
        )
    h = auth(tk["il_ist"])
    base = {
        "name": "Duraklatma",
        "template_id": tpl["id"],
        "filters": {"tags_any": [tag]},
        "variable_values": {"yer": "İl binası"},
    }

    cid = (await client.post("/api/v1/campaigns", json=base, headers=h)).json()["id"]
    await client.post(f"/api/v1/campaigns/{cid}/launch", headers=h)
    assert (await client.post(f"/api/v1/campaigns/{cid}/pause", headers=h)).json()["status"] == "PAUSED"
    res = await svc.run_campaign(
        sessionmaker_, uuid.UUID(cid), client=mock_client, limiter=MemoryRateLimiter(), sleep=no_sleep
    )
    assert res.stopped and res.sent == 0
    assert (await client.post(f"/api/v1/campaigns/{cid}/resume", headers=h)).json()["status"] == "RUNNING"
    assert dispatched.count(uuid.UUID(cid)) == 2
    assert (await client.post(f"/api/v1/campaigns/{cid}/cancel", headers=h)).json()["status"] == "CANCELLED"
    res = await svc.run_campaign(
        sessionmaker_, uuid.UUID(cid), client=mock_client, limiter=MemoryRateLimiter(), sleep=no_sleep
    )
    assert res.stopped and res.sent == 0

    # Zamanlanmış kampanya: SCHEDULED → zamanı gelince başlatılır
    future = (datetime.now(UTC) + timedelta(hours=2)).isoformat()
    sid = (await client.post("/api/v1/campaigns", json=base | {"scheduled_at": future}, headers=h)).json()["id"]
    sl = await client.post(f"/api/v1/campaigns/{sid}/launch", headers=h)
    assert sl.json()["status"] == "SCHEDULED" and uuid.UUID(sid) not in dispatched
    async with sessionmaker_() as s:
        due = await svc.due_scheduled(s, datetime.now(UTC) + timedelta(hours=3))
        assert uuid.UUID(sid) in [c.id for c in due]
        camp = next(c for c in due if c.id == uuid.UUID(sid))
        assert await svc.start_campaign(s, camp) == 3
        await s.commit()
    assert (await client.get(f"/api/v1/campaigns/{sid}", headers=h)).json()["status"] == "RUNNING"

    # Rızalı kimse yoksa başlatılamaz
    empty = (
        await client.post("/api/v1/campaigns", json=base | {"filters": {"tags_any": ["yok_boyle_etiket"]}}, headers=h)
    ).json()["id"]
    r = await client.post(f"/api/v1/campaigns/{empty}/launch", headers=h)
    assert r.status_code == 422 and r.json()["detail"]["code"] == "NO_ELIGIBLE"
    assert (await client.delete(f"/api/v1/campaigns/{empty}", headers=h)).status_code == 204
    assert (await client.post("/api/v1/campaigns", json=base, headers=auth(tk["gonullu"]))).status_code == 403


# ================================================================== karar ağacı
@pytest.fixture
async def flows(db, ctx):
    await seed_flows(db, ctx["users"]["super"])
    await db.commit()


async def inbound(client, phone, **kw):
    r = await post_signed(client, wp.inbound_message(phone, **kw))
    assert r.status_code == 200, r.text
    return r


async def latest_run(db, phone) -> FlowRun:
    member = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one()
    return (
        (await db.execute(select(FlowRun).where(FlowRun.member_id == member.id).order_by(FlowRun.created_at.desc())))
        .scalars()
        .first()
    )


async def test_opt_out_and_opt_in_system_flows(client, db, ctx, flows, mock_client):
    m = await create_member(
        client, ctx["tokens"]["super"], district_id=ctx["kadikoy"].id, opt_in_status=True, consent_note="Form"
    )
    # Konuşma temsilcideyken bile DURDUR çalışmalı
    await inbound(client, m["phone"], text="selam")
    conv = (
        (await db.execute(select(Conversation).where(Conversation.member_id == uuid.UUID(m["id"])))).scalars().first()
    )
    conv.bot_active = False
    await db.commit()

    await inbound(client, m["phone"], text="  Durdur! ")
    member = await db.get(Member, uuid.UUID(m["id"]))
    await db.refresh(member)
    assert member.opt_in_status is False and member.opt_out_timestamp is not None
    assert "bilgilendirme_durdurdu" in member.tags
    ev = (
        (
            await db.execute(
                select(ConsentEvent).where(ConsentEvent.member_id == member.id).order_by(ConsentEvent.created_at)
            )
        )
        .scalars()
        .all()
    )
    assert ev[-1].action.value == "OPT_OUT" and ev[-1].source == "whatsapp" and ev[-1].evidence["message_id"]
    assert "gönderilmeyecektir" in mock_client.sent[-1]["text"]["body"]

    await inbound(client, m["phone"], text="BAŞLAT")
    await db.refresh(member)
    assert member.opt_in_status is True and "bilgilendirme_durdurdu" not in member.tags
    # Şablon butonu "Bilgilendirme Durdur" da rızayı kaldırır
    await inbound(client, m["phone"], kind="template_button", reply_title="Bilgilendirme Durdur")
    await db.refresh(member)
    assert member.opt_in_status is False


async def test_volunteer_flow_end_to_end(client, db, ctx, flows, mock_client):
    phone = rand_phone()
    await inbound(client, phone, text="Gönüllü olmak istiyorum!")
    sent = mock_client.sent[-1]
    assert sent["interactive"]["type"] == "button" and "üyesi misiniz" in sent["interactive"]["body"]["text"]
    run = await latest_run(db, phone)
    assert run.status == FlowRunStatus.WAITING_INPUT

    await inbound(client, phone, kind="button_reply", reply_id="uye_hayir", reply_title="Hayır")
    # Yeni kişinin ili yok → önce il listesi
    prov_list = mock_client.sent[-1]["interactive"]
    assert prov_list["type"] == "list"
    rows = prov_list["action"]["sections"][0]["rows"]
    if len(rows) == 10:  # 81 il yüklüyse liste sayfalıdır
        assert rows[-1]["id"] == "__more__:1"
    await inbound(client, phone, text="istanbul")  # il adını yazarak seçti
    dist_list = mock_client.sent[-1]["interactive"]
    titles = [r["title"] for r in dist_list["action"]["sections"][0]["rows"] if not r["id"].startswith("__")]
    assert titles == sorted(titles, key=tr_sort_key)
    await inbound(client, phone, text="kadıköy")  # listeden seçmek yerine yazdı
    interest = mock_client.sent[-1]["interactive"]
    assert interest["action"]["button"] == "Alan Seç"
    await inbound(client, phone, kind="list_reply", reply_id="egitim", reply_title="Eğitim")
    await inbound(client, phone, kind="button_reply", reply_id="gorev_saha", reply_title="Saha / Stant")
    assert "Başvurunuz ilçe sorumlumuza iletildi" in mock_client.sent[-1]["text"]["body"]

    member = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one()
    await db.refresh(member)
    assert member.district_id == ctx["kadikoy"].id and member.province_id == 34
    assert "gonullu_aday" in member.tags and "egitim" in member.interests
    run = await latest_run(db, phone)
    await db.refresh(run)
    assert run.status == FlowRunStatus.COMPLETED and run.context["gorev"] == "gorev_saha"

    va = (
        await db.execute(select(VolunteerApplication).where(VolunteerApplication.member_id == member.id))
    ).scalar_one()
    assert va.interest == "Eğitim" and va.requested_task == "Saha / Stant" and va.district_id == ctx["kadikoy"].id
    notes = (
        (await db.execute(select(Notification).where(Notification.user_id == ctx["users"]["ilce_kad"].id)))
        .scalars()
        .all()
    )
    assert any("Saha / Stant" in (n.body or "") for n in notes)
    # Bildirim bağlantısı panelin gelen kutusu adresine gider (eski /inbox/ yolu yok)
    conv = (await db.execute(select(Conversation).where(Conversation.member_id == member.id))).scalars().first()
    assert any(n.link == f"/gelen-kutusu?k={conv.id}" for n in notes if "Saha / Stant" in (n.body or ""))
    assert not any((n.link or "").startswith("/inbox/") for n in notes)
    assert (await db.execute(select(Task).where(Task.member_id == member.id))).scalar_one()

    # İlçe yöneticisi başvuruyu görür; Ankara il yöneticisi görmez
    r = await client.get("/api/v1/volunteer-applications", headers=auth(ctx["tokens"]["ilce_kad"]))
    row = next(x for x in r.json()["items"] if x["id"] == str(va.id))
    assert row["member_name"] == member.full_name  # panel üye adını ayrı sorgu olmadan gösterir
    tasks = (await client.get("/api/v1/tasks", headers=auth(ctx["tokens"]["ilce_kad"]))).json()["items"]
    assert any(t["member_name"] == member.full_name for t in tasks)


async def test_flow_invalid_answers_hand_off_and_paged_lists(client, db, ctx, flows, mock_client):
    phone = rand_phone()
    await inbound(client, phone, text="selam")
    for _ in range(2):
        await inbound(client, phone, text="bilmiyorum")
        assert mock_client.sent[-1]["type"] == "interactive"  # soru tekrar soruldu
        assert "seçeneklerden birini" in mock_client.sent[-2]["text"]["body"]
    await inbound(client, phone, text="hala bilmiyorum")
    run = await latest_run(db, phone)
    await db.refresh(run)
    assert run.status == FlowRunStatus.HANDED_OFF
    conv = await db.get(Conversation, run.conversation_id)
    await db.refresh(conv)
    assert conv.bot_active is False and conv.assigned_user_id is not None
    count = len(mock_client.sent)
    await inbound(client, phone, text="merhaba")  # temsilcideyken bot yeni akış başlatmaz
    assert len(mock_client.sent) == count

    # 12 ilçeli il: sayfalı liste
    await db.execute(insert(Province).values(id=99, name="Testil", slug="testil").on_conflict_do_nothing())
    for i in range(1, 13):
        await db.execute(insert(District).values(province_id=99, name=f"Testilçe {i:02d}").on_conflict_do_nothing())
    await db.commit()
    p2 = rand_phone()
    db.add(Member(full_name="Sayfa Testi", phone=p2, province_id=99))
    await db.commit()
    await inbound(client, p2, text="merhaba")
    await inbound(client, p2, kind="button_reply", reply_id="uye_evet", reply_title="Evet, üyeyim")
    rows = mock_client.sent[-1]["interactive"]["action"]["sections"][0]["rows"]
    assert len(rows) == 10 and rows[-1]["id"] == "__more__:1"
    await inbound(client, p2, kind="list_reply", reply_id="__more__:1", reply_title="Diğer seçenekler ▸")
    rows = mock_client.sent[-1]["interactive"]["action"]["sections"][0]["rows"]
    assert [r["title"] for r in rows[:3]] == ["Testilçe 10", "Testilçe 11", "Testilçe 12"]
    await inbound(client, p2, text="Testilçe 11")
    m2 = (await db.execute(select(Member).where(Member.phone == p2))).scalar_one()
    await db.refresh(m2)
    d11 = (await db.execute(select(District).where(District.name == "Testilçe 11"))).scalar_one()
    assert m2.district_id == d11.id


async def test_event_invite_button_records_attendance(client, db, ctx, flows, mock_client, sessionmaker_, dispatched):
    definition = dict(
        category=TemplateCategory.UTILITY,
        parameter_format=ParameterFormat.NAMED,
        kind=TemplateKind.TEXT,
        status=TemplateStatus.APPROVED,
        components=[
            {
                "type": "BODY",
                "text": "Sayın {{uye_adi}}, ilçe toplantımıza davetlisiniz. Katılacak mısınız?",
                "example": {"body_text_named_params": [{"param_name": "uye_adi", "example": "Ayşe"}]},
            },
            {
                "type": "BUTTONS",
                "buttons": [
                    {"type": "QUICK_REPLY", "text": t} for t in ("Katılacağım", "Katılamayacağım", "Detaylı Bilgi")
                ],
            },
        ],
        variable_mapping={"uye_adi": "member.first_name"},
    )
    # Akış tetikleyicisi bu şablon adını bekler; seed çalıştıysa kayıt zaten vardır
    tpl = (
        await db.execute(select(Template).where(Template.name == "ilce_toplanti_daveti", Template.language == "tr"))
    ).scalar_one_or_none()
    if tpl is None:
        tpl = Template(name="ilce_toplanti_daveti", language="tr", **definition)
        db.add(tpl)
    else:
        for k, v in definition.items():
            setattr(tpl, k, v)
    event = Event(
        name="İlçe Danışma Toplantısı",
        province_id=34,
        district_id=ctx["kadikoy"].id,
        starts_at=datetime.now(UTC) + timedelta(days=3),
        location="Moda",
    )
    db.add(event)
    await db.commit()
    tag = f"dvt_{uuid.uuid4().hex[:6]}"
    m = await create_member(
        client,
        ctx["tokens"]["super"],
        full_name="Deniz Ak",
        tags=[tag],
        district_id=ctx["kadikoy"].id,
        opt_in_status=True,
        consent_note="Form",
    )
    h = auth(ctx["tokens"]["ilce_kad"])
    body = {
        "name": "Toplantı daveti",
        "template_id": str(tpl.id),
        "filters": {"tags_any": [tag]},
        "event_id": str(event.id),
    }
    cid = (await client.post("/api/v1/campaigns", json=body, headers=h)).json()["id"]
    assert (await client.post(f"/api/v1/campaigns/{cid}/launch", headers=h)).status_code == 200
    await svc.run_campaign(
        sessionmaker_, uuid.UUID(cid), client=mock_client, limiter=MemoryRateLimiter(), sleep=no_sleep
    )
    rec = (
        await db.execute(select(CampaignRecipient).where(CampaignRecipient.campaign_id == uuid.UUID(cid)))
    ).scalar_one()
    assert rec.wamid

    await inbound(client, m["phone"], kind="template_button", reply_title="Katılacağım", context_wamid=rec.wamid)
    att = (
        await db.execute(select(EventAttendance).where(EventAttendance.member_id == uuid.UUID(m["id"])))
    ).scalar_one()
    assert att.event_id == event.id and att.status == AttendanceStatus.GOING
    member = await db.get(Member, uuid.UUID(m["id"]))
    await db.refresh(member)
    assert "etkinlik_katilacak" in member.tags
    assert "Katılımınızı kaydettik" in mock_client.sent[-1]["text"]["body"]
    await db.refresh(rec)
    assert rec.replied_at and rec.button_payload == "Katılacağım"
    st = (await client.get(f"/api/v1/campaigns/{cid}/stats", headers=h)).json()
    assert st["replied"] == 1 and st["button_clicks"] == {"Katılacağım": 1}

    # Fikrini değiştirdi
    await inbound(client, m["phone"], kind="template_button", reply_title="Katılamayacağım", context_wamid=rec.wamid)
    await db.refresh(att)
    assert att.status == AttendanceStatus.NOT_GOING
    await db.refresh(member)
    assert "etkinlik_katilamiyor" in member.tags and "etkinlik_katilacak" not in member.tags


async def test_flow_branches_directly_on_answer(client, db, ctx, flows, mock_client):
    h = auth(ctx["tokens"]["super"])
    graph = {
        "nodes": [
            {"id": "t", "type": "TRIGGER", "data": {}},
            {
                "id": "q",
                "type": "SEND_INTERACTIVE_BUTTONS",
                "data": {
                    "body": "Toplantıya gelecek misiniz?",
                    "buttons": [{"id": "e", "title": "Evet"}, {"id": "h", "title": "Hayır"}],
                },
            },
            {"id": "a", "type": "SEND_TEXT", "data": {"text": "Sizi bekliyoruz"}},
            {"id": "b", "type": "SEND_TEXT", "data": {"text": "Bir dahaki sefere"}},
        ],
        "edges": [
            {"id": "0", "source": "t", "target": "q"},
            {"id": "1", "source": "q", "sourceHandle": "e", "target": "a"},
            {"id": "2", "source": "q", "sourceHandle": "h", "target": "b"},
        ],
    }
    body = {"name": "Dallanma", "priority": 70, "trigger_config": {"keywords": ["teyit"]}, "draft_graph": graph}
    fid = (await client.post("/api/v1/flows", json=body, headers=h)).json()["id"]
    assert (await client.post(f"/api/v1/flows/{fid}/publish", headers=h)).status_code == 200
    await client.post(f"/api/v1/flows/{fid}/active", json={"active": True}, headers=h)

    for reply_id, title, expected in (("e", "Evet", "Sizi bekliyoruz"), ("h", "Hayır", "Bir dahaki sefere")):
        phone = rand_phone()
        await inbound(client, phone, text="teyit")
        await inbound(client, phone, kind="button_reply", reply_id=reply_id, reply_title=title)
        assert mock_client.sent[-1]["text"]["body"] == expected
        assert (await latest_run(db, phone)).status == FlowRunStatus.COMPLETED


async def test_flow_management_api(client, db, ctx, flows):
    tk = ctx["tokens"]
    h = auth(tk["super"])
    flows_list = (await client.get("/api/v1/flows", headers=auth(tk["ilce_kad"]))).json()
    assert [f["key"] for f in flows_list][:2] == ["global_opt_out", "global_opt_in"]
    opt_out = flows_list[0]
    assert (
        await client.post(f"/api/v1/flows/{opt_out['id']}/active", json={"active": False}, headers=h)
    ).status_code == 409
    assert (await client.delete(f"/api/v1/flows/{opt_out['id']}", headers=h)).status_code == 409

    graph = {
        "nodes": [{"id": "t", "type": "TRIGGER", "data": {}}, {"id": "s", "type": "SEND_TEXT", "data": {"text": ""}}],
        "edges": [{"id": "1", "source": "t", "target": "s"}],
    }
    new = {"name": "Bağış bilgisi", "priority": 60, "trigger_config": {"keywords": ["bağış"]}, "draft_graph": graph}
    assert (await client.post("/api/v1/flows", json=new, headers=auth(tk["il_ist"]))).status_code == 403
    r = await client.post("/api/v1/flows", json=new, headers=h)
    assert r.status_code == 201, r.text
    fid = r.json()["id"]
    assert r.json()["is_active"] is False
    assert (await client.post(f"/api/v1/flows/{fid}/active", json={"active": True}, headers=h)).status_code == 409
    bad = await client.post(f"/api/v1/flows/{fid}/publish", headers=h)
    assert bad.status_code == 422 and bad.json()["detail"]["code"] == "INVALID_GRAPH"

    graph["nodes"][1]["data"]["text"] = "Bağış için il başkanlığımızı arayabilirsiniz."
    assert (await client.put(f"/api/v1/flows/{fid}", json={"draft_graph": graph}, headers=h)).json()[
        "has_unpublished_changes"
    ]
    pub = await client.post(f"/api/v1/flows/{fid}/publish", headers=h)
    assert pub.status_code == 200 and pub.json()["published_version"] == 1 and not pub.json()["has_unpublished_changes"]
    assert (await client.post(f"/api/v1/flows/{fid}/active", json={"active": True}, headers=h)).json()["is_active"]

    v = await client.post("/api/v1/flows/validate", json={"nodes": [], "edges": []}, headers=h)
    assert v.json()["ok"] is False
    assert (await client.get("/api/v1/flows/node-types", headers=h)).json()["types"]
    assert (await client.delete(f"/api/v1/flows/{fid}", headers=h)).status_code == 204


# ================================================================== gelen kutusu
async def test_inbox_scope_reply_assign_resolve(client, db, ctx, mock_client):
    tk = ctx["tokens"]
    m = await create_member(client, tk["super"], full_name="Gelen Kutusu", district_id=ctx["kadikoy"].id)
    far = await create_member(client, tk["super"], full_name="Ankara Kişisi", district_id=ctx["cankaya"].id)
    await inbound(client, m["phone"], text="Bir sorum var")
    await inbound(client, far["phone"], text="Ankara'dan merhaba")

    lst = (
        await client.get("/api/v1/inbox/conversations", params={"q": "gelen kutusu"}, headers=auth(tk["ilce_kad"]))
    ).json()
    assert lst["total"] == 1
    item = lst["items"][0]
    assert item["last_message"]["preview"] == "Bir sorum var" and item["service_window_open"]
    conv_id = item["id"]
    far_conv = (await db.execute(select(Conversation).where(Conversation.member_id == uuid.UUID(far["id"])))).scalar()
    assert (
        await client.get(f"/api/v1/inbox/conversations/{far_conv.id}", headers=auth(tk["ilce_kad"]))
    ).status_code == 404
    assert (await client.get(f"/api/v1/inbox/conversations/{conv_id}", headers=auth(tk["gonullu"]))).status_code == 404

    # Başka ilçedeki gönüllüye atanamaz; kendi ilçesindekine atanır
    usk_vol = await make_user(
        db,
        UserRole.VOLUNTEER,
        province_id=34,
        district_id=(await db.execute(select(District.id).where(District.name == "Üsküdar"))).scalar(),
    )
    r = await client.post(
        f"/api/v1/inbox/conversations/{conv_id}/assign", json={"user_id": str(usk_vol.id)}, headers=auth(tk["il_ist"])
    )
    assert r.status_code == 422
    r = await client.post(
        f"/api/v1/inbox/conversations/{conv_id}/assign",
        json={"user_id": str(ctx["users"]["gonullu"].id)},
        headers=auth(tk["ilce_kad"]),
    )
    assert r.status_code == 200 and r.json()["status"] == "ASSIGNED" and r.json()["bot_active"] is False

    vol = auth(tk["gonullu"])
    notes = (await client.get("/api/v1/notifications", params={"unread": True}, headers=vol)).json()
    assert any(n["link"] == f"/gelen-kutusu?k={conv_id}" for n in notes)
    assert (await client.post("/api/v1/notifications/read-all", headers=vol)).json()["updated"] >= 1
    d = (await client.get(f"/api/v1/inbox/conversations/{conv_id}", headers=vol)).json()
    assert "*" in d["member"]["phone"] and d["messages"][0]["content"]["text"] == "Bir sorum var"
    assert (await client.get("/api/v1/inbox/summary", headers=vol)).json()["mine"] == 1

    rep = await client.post(
        f"/api/v1/inbox/conversations/{conv_id}/reply", json={"text": "Merhaba, yardımcı olayım."}, headers=vol
    )
    assert rep.status_code == 200 and rep.json()["status"] == "SENT"
    assert mock_client.sent[-1]["text"]["body"] == "Merhaba, yardımcı olayım."
    n = await client.post(f"/api/v1/inbox/conversations/{conv_id}/notes", json={"body": "Aidat sorusu"}, headers=vol)
    assert n.status_code == 201
    assert (
        await client.post(f"/api/v1/inbox/conversations/{conv_id}/assign", json={"user_id": None}, headers=vol)
    ).status_code == 403

    r = await client.post(f"/api/v1/inbox/conversations/{conv_id}/resolve", headers=vol)
    assert r.json()["status"] == "RESOLVED"
    assert (
        await client.post(
            f"/api/v1/inbox/conversations/{conv_id}/reply", json={"text": "x"}, headers=auth(tk["ilce_kad"])
        )
    ).status_code == 409
    # Üye tekrar yazınca yeni konuşma açılır; eskisi yeniden açılamaz
    await inbound(client, m["phone"], text="Bir sorum daha var")
    convs = (await db.execute(select(Conversation).where(Conversation.member_id == uuid.UUID(m["id"])))).scalars().all()
    assert len(convs) == 2
    r = await client.post(f"/api/v1/inbox/conversations/{conv_id}/reopen", headers=auth(tk["ilce_kad"]))
    assert r.status_code == 409

    # Pencere kapalıysa temsilci serbest metin gönderemez
    member = await db.get(Member, uuid.UUID(m["id"]))
    member.last_inbound_at = datetime.now(UTC) - timedelta(hours=25)
    await db.commit()
    new_conv = next(c for c in convs if str(c.id) != conv_id)
    r = await client.post(
        f"/api/v1/inbox/conversations/{new_conv.id}/reply", json={"text": "Geç yanıt"}, headers=auth(tk["ilce_kad"])
    )
    assert r.status_code == 409 and r.json()["detail"]["code"] == "WINDOW_CLOSED"

    tasks = await client.get("/api/v1/tasks", headers=auth(tk["ilce_kad"]))
    assert tasks.status_code == 200


async def test_inbound_and_bot_reply_are_ordered(client, db, flows):
    """Aynı webhook işleminde yazılan gelen mesaj ve bot yanıtları gerçek sırasıyla listelenir."""
    phone = rand_phone()
    await inbound(client, phone, text="merhaba")
    await inbound(client, phone, kind="button_reply", reply_id="uye_hayir", reply_title="Hayır")
    member = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one()
    from app.models import Message

    msgs = (
        (await db.execute(select(Message).where(Message.member_id == member.id).order_by(Message.created_at)))
        .scalars()
        .all()
    )
    assert [m.direction.value for m in msgs] == ["INBOUND", "OUTBOUND", "INBOUND", "OUTBOUND"]
    assert len({m.created_at for m in msgs}) == 4


async def test_reports_overview_and_events(client, db, ctx):
    tk = ctx["tokens"]
    m = await create_member(client, tk["super"], district_id=ctx["kadikoy"].id, opt_in_status=True, consent_note="F")
    await inbound(client, m["phone"], text="rapor için mesaj")
    r = await client.get("/api/v1/reports/overview", headers=auth(tk["ilce_kad"]))
    assert r.status_code == 200, r.text
    data = r.json()
    assert data["members"]["total"] >= 1 and data["members"]["opted_in"] >= 1
    assert len(data["traffic"]) == 14 and data["traffic"][-1]["inbound"] >= 1
    assert all(d["name"] == "Kadıköy" for d in data["districts"])  # ilçe yöneticisi yalnızca kendi ilçesi
    assert (await client.get("/api/v1/reports/overview", headers=auth(tk["gonullu"]))).status_code == 403
    db.add(
        Event(
            name="Rapor Etkinliği",
            province_id=34,
            district_id=ctx["kadikoy"].id,
            starts_at=datetime.now(UTC) + timedelta(days=1),
        )
    )
    await db.commit()
    ev = (await client.get("/api/v1/events", headers=auth(tk["ilce_kad"]))).json()
    assert any(e["name"] == "Rapor Etkinliği" for e in ev)


async def test_inbox_member_filter_includes_resolved(client, db, ctx):
    tk = ctx["tokens"]
    m = await create_member(client, tk["super"], district_id=ctx["kadikoy"].id, opt_in_status=True, consent_note="F")
    await inbound(client, m["phone"], text="üye filtresi")
    r = await client.get("/api/v1/inbox/conversations", params={"member_id": m["id"]}, headers=auth(tk["ilce_kad"]))
    items = r.json()["items"]
    assert len(items) == 1 and items[0]["member"]["id"] == m["id"]
    cid = items[0]["id"]
    assert (
        await client.post(f"/api/v1/inbox/conversations/{cid}/resolve", headers=auth(tk["ilce_kad"]))
    ).status_code == 200
    r = await client.get("/api/v1/inbox/conversations", params={"member_id": m["id"]}, headers=auth(tk["ilce_kad"]))
    assert [c["status"] for c in r.json()["items"]] == ["RESOLVED"]


async def test_audit_log_includes_actor_name(client, ctx):
    tk = ctx["tokens"]
    await create_member(client, tk["super"], district_id=ctx["kadikoy"].id, opt_in_status=True, consent_note="F")
    r = await client.get(
        "/api/v1/audit-logs", params={"action": "member.create", "limit": 5}, headers=auth(tk["super"])
    )
    assert r.status_code == 200, r.text
    assert r.json()["items"][0]["actor_name"]
