"""Şikâyet asistanı: mesajları anlar, güvenliyse cevaplar, değilse taslak bırakıp görevliye bildirir."""

from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from PIL import Image
from sqlalchemy import select, update

from app.ai import AiError, month_spend
from app.core.config import get_settings
from app.models import Authority, Complaint, Conversation, Member, Message, Notification
from app.models.enums import MessageDirection, MessageStatus, MessageType, UserRole
from app.services import assistant
from app.services.assistant import (
    ACK_TEXT,
    HANDOFF_TEXT,
    INTRO_TEXT,
    REASON_NO_REPLY,
    REASON_STAFF_TOOK_OVER,
    process_conversation,
)
from app.services.messaging import get_or_open_conversation
from app.whatsapp import webhook_payloads as wp
from app.workers import tasks
from tests.conftest import get_district, make_user
from tests.helpers import post_signed, rand_phone

COMPLAINT_TEXT = "Yeşilköy'de çöpler 3 gündür alınmıyor"


def _resp(**kw) -> dict:
    return {
        "intent": "complaint",
        "category": "Temizlik ve çöp",
        "neighborhood": "Yeşilköy",
        "location_text": None,
        "urgency": "NORMAL",
        "summary": "Yeşilköy'de çöpler 3 gündür toplanmıyor.",
        "missing": [],
        "reply_text": "Şikâyetinizi ilgili birime ilettik, takip ediyoruz.",
        "authority_id": None,
        "email_subject": None,
        "email_body": None,
        "confidence": 0.9,
    } | kw


@pytest.fixture
async def bakirkoy(db):
    d = await get_district(db, "Bakırköy")
    admin = await make_user(db, UserRole.DISTRICT_ADMIN, province_id=34, district_id=d.id)
    return {"district": d, "admin": admin}


async def _citizen(db, bakirkoy, name: str = "Ayşe Yılmaz", phone: str | None = None) -> tuple[Member, Conversation]:
    m = Member(
        full_name=name,
        search_key=name.lower(),
        phone=phone or rand_phone(),
        province_id=34,
        district_id=bakirkoy["district"].id,
        last_inbound_at=datetime.now(UTC),
    )
    db.add(m)
    await db.flush()
    conv = await get_or_open_conversation(db, m)
    await db.commit()
    return m, conv


async def _inbound(db, member, conv, text: str | None = None, *, kind=MessageType.TEXT, asset_id=None) -> Message:
    content: dict = {"text": text} if kind == MessageType.TEXT else {"media_id": uuid.uuid4().hex, "caption": text}
    if asset_id is not None:
        content["asset_id"] = str(asset_id)
    msg = Message(
        conversation_id=conv.id,
        member_id=member.id,
        direction=MessageDirection.INBOUND,
        type=kind,
        content=content,
        status=MessageStatus.RECEIVED,
        sent_at=datetime.now(UTC),
    )
    db.add(msg)
    await db.commit()
    return msg


async def _run(db, conv, mock_client, mock_ai):
    out = await process_conversation(db, conv.id, client=mock_client, ai=mock_ai)
    db.expunge_all()  # sonraki db.get taze okur; elimizdeki nesneler yüklü kalır
    return out


def _bodies(mock_client, since: int) -> list[str]:
    return [p["text"]["body"] for p in mock_client.sent[since:] if p.get("type") == "text"]


async def _notifications(db, user) -> list[Notification]:
    return list((await db.execute(select(Notification).where(Notification.user_id == user.id))).scalars())


# ------------------------------------------------------------------ otomatik cevap
async def test_routine_complaint_auto_reply_creates_complaint(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    msg = await _inbound(db, m, conv, COMPLAINT_TEXT)
    mock_ai.next_response = _resp()
    before = len(mock_client.sent)

    c = await _run(db, conv, mock_client, mock_ai)

    assert isinstance(c, Complaint)
    c = await db.get(Complaint, c.id)
    assert c.category == "Temizlik ve çöp" and c.neighborhood == "Yeşilköy" and c.needs_review is False
    assert c.member_id == m.id and c.conversation_id == conv.id and c.district_id == bakirkoy["district"].id
    assert c.message_ids == [msg.id] and c.ai_confidence == pytest.approx(0.9)
    bodies = _bodies(mock_client, before)
    assert len(bodies) == 1
    assert bodies[0].startswith(INTRO_TEXT) and bodies[0].endswith("takip ediyoruz.")
    assert (await db.get(Message, msg.id)).content["assistant_done"] is True
    assert (await db.get(Conversation, conv.id)).assistant_intro_sent_at is not None
    # İkinci çalıştırma işlenmiş mesajı tekrar işlemez
    assert await _run(db, conv, mock_client, mock_ai) is None
    assert len(mock_ai.calls) == 1


async def test_intro_sent_only_once(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    mock_ai.next_response = _resp()
    await _run(db, conv, mock_client, mock_ai)

    before = len(mock_client.sent)
    second = await _inbound(db, m, conv, "Ayrıca konteyner de kırık")
    c = await _run(db, conv, mock_client, mock_ai)
    bodies = _bodies(mock_client, before)
    assert len(bodies) == 1 and INTRO_TEXT not in bodies[0]
    # Vatandaşın NEW durumdaki açık şikâyetine eklenir, yeni şikâyet açılmaz
    rows = (await db.execute(select(Complaint).where(Complaint.member_id == m.id))).scalars().all()
    assert len(rows) == 1 and rows[0].id == c.id and second.id in rows[0].message_ids and len(rows[0].message_ids) == 2


async def test_burst_messages_make_one_complaint(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    a1, a2 = uuid.uuid4(), uuid.uuid4()
    await _inbound(db, m, conv, kind=MessageType.IMAGE, asset_id=a1)
    await _inbound(db, m, conv, kind=MessageType.IMAGE, asset_id=a2)
    await _inbound(db, m, conv, kind=MessageType.VIDEO)  # indirilmesi henüz bitmemiş
    mock_ai.next_response = _resp()
    before = len(mock_client.sent)

    await _run(db, conv, mock_client, mock_ai)

    rows = (await db.execute(select(Complaint).where(Complaint.member_id == m.id))).scalars().all()
    assert len(rows) == 1
    assert sorted(rows[0].evidence_asset_ids) == sorted([a1, a2]) and len(rows[0].message_ids) == 4
    assert len(_bodies(mock_client, before)) == 1 and len(mock_ai.calls) == 1
    user = mock_ai.calls[0]["user"]
    assert "2 fotoğraf" in user and "1 video" in user


# ------------------------------------------------------------------ taslak ve bildirim
async def test_sensitive_goes_to_draft_and_notifies(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, "Komşum bana şiddet uyguluyor")
    mock_ai.next_response = _resp(intent="sensitive", category="Güvenlik", reply_text="Taslak cevap", confidence=0.95)
    before = len(mock_client.sent)

    c = await _run(db, conv, mock_client, mock_ai)

    assert _bodies(mock_client, before) == []
    c = await db.get(Complaint, c.id)
    assert c.needs_review is True and c.draft_reply == "Taslak cevap" and c.review_reason
    notes = await _notifications(db, bakirkoy["admin"])
    assert [(n.type, n.link) for n in notes] == [("complaint_review", f"/sikayetler/{c.id}")]
    assert (await db.get(Conversation, conv.id)).assistant_intro_sent_at is None


async def test_low_confidence_and_auto_reply_off_go_to_draft(db, bakirkoy, mock_client, mock_ai, monkeypatch):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    mock_ai.next_response = _resp(confidence=0.5)
    before = len(mock_client.sent)
    c = await _run(db, conv, mock_client, mock_ai)
    assert _bodies(mock_client, before) == [] and (await db.get(Complaint, c.id)).needs_review is True

    monkeypatch.setattr(get_settings(), "assistant_auto_reply", False)
    m2, conv2 = await _citizen(db, bakirkoy)
    await _inbound(db, m2, conv2, COMPLAINT_TEXT)
    mock_ai.next_response = _resp(confidence=0.99)
    c2 = await _run(db, conv2, mock_client, mock_ai)
    assert _bodies(mock_client, before) == [] and (await db.get(Complaint, c2.id)).needs_review is True


async def test_mock_ai_on_real_line_never_auto_sends(db, bakirkoy, mock_client, mock_ai, monkeypatch):
    """Gerçek WhatsApp hattında sahte yapay zekâ çalışıyorsa her cevap taslak kalır (otomatik cevap kapalı sayılır)."""
    monkeypatch.setattr(get_settings(), "whatsapp_mock_mode", False)
    monkeypatch.setattr(get_settings(), "assistant_auto_reply", True)
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    mock_ai.next_response = _resp(confidence=0.99)
    before = len(mock_client.sent)
    c = await _run(db, conv, mock_client, mock_ai)
    assert _bodies(mock_client, before) == []
    c = await db.get(Complaint, c.id)
    assert c.needs_review is True and c.review_reason == assistant.REASON_MOCK_AI and c.draft_reply


async def test_ai_failure_summary_is_masked(db, bakirkoy, mock_client, mock_ai, monkeypatch):
    async def boom(**kw):
        raise AiError("servis yok")

    phone = rand_phone()
    m, conv = await _citizen(db, bakirkoy, name="Ayşe Yılmaz", phone=phone)
    await _inbound(db, m, conv, f"Ben Ayşe Yılmaz, numaram {phone}. {COMPLAINT_TEXT}")
    monkeypatch.setattr(mock_ai, "complete_json", boom)
    c = await _run(db, conv, mock_client, mock_ai)
    summary = (await db.get(Complaint, c.id)).summary
    assert "Ayşe" not in summary and "Yılmaz" not in summary and phone not in summary
    assert "[AD]" in summary and "[TELEFON]" in summary and "Yeşilköy" in summary


async def test_gorevli_while_flow_waits_cancels_run_and_hands_off(client, db, assistant_queue, mock_client):
    from app.models import FlowRun
    from app.models.enums import FlowRunStatus
    from app.seed.runner import seed_flows

    await seed_flows(db, await make_user(db, UserRole.SUPER_ADMIN))
    await db.commit()
    phone = rand_phone()
    await post_signed(client, wp.inbound_message(phone, text="Gönüllü olmak istiyorum!"))
    member = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one()
    run = (await db.execute(select(FlowRun).where(FlowRun.member_id == member.id))).scalar_one()
    assert run.status == FlowRunStatus.WAITING_INPUT
    assert assistant_queue == []

    before = len(mock_client.sent)
    await post_signed(client, wp.inbound_message(phone, text="Görevli"))
    assert mock_client.sent[before:] == []  # akış bu mesajı soruya cevap saymadı
    await db.refresh(run)
    assert run.status == FlowRunStatus.EXPIRED and run.context["_cancelled_by"] == "handoff:görevli"
    assert len(assistant_queue) == 1  # görevliye aktarma asistanda yapılır
    msg = (
        (
            await db.execute(
                select(Message)
                .where(Message.member_id == member.id, Message.direction == MessageDirection.INBOUND)
                .order_by(Message.created_at.desc())
            )
        )
        .scalars()
        .first()
    )
    assert "handled_by_flow" not in msg.content


async def test_off_topic_opens_no_complaint_and_links_conversation(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, "Maç kaç kaç bitti?")
    mock_ai.next_response = _resp(intent="off_topic", reply_text="Bu konuda yardımcı olamıyorum.", confidence=0.95)
    before = len(mock_client.sent)

    assert await _run(db, conv, mock_client, mock_ai) is None

    assert _bodies(mock_client, before) == []
    assert (await db.execute(select(Complaint).where(Complaint.member_id == m.id))).first() is None
    notes = await _notifications(db, bakirkoy["admin"])
    assert [(n.type, n.link) for n in notes] == [("complaint_review", f"/gelen-kutusu?k={conv.id}")]


async def test_missing_info_question_is_sent_under_same_rule(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, "Sokak lambası yanmıyor")
    mock_ai.next_response = _resp(
        category="Elektrik ve aydınlatma", neighborhood=None, missing=["mahalle"],
        reply_text="Hangi mahallede olduğunu yazar mısınız?",
    )  # fmt: skip
    before = len(mock_client.sent)
    c = await _run(db, conv, mock_client, mock_ai)
    assert _bodies(mock_client, before)[0].endswith("Hangi mahallede olduğunu yazar mısınız?")
    assert (await db.get(Complaint, c.id)).neighborhood is None


# ------------------------------------------------------------------ susma ve görevliye aktarma
async def test_bot_inactive_or_gorevli_keyword_silences_assistant(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    conv.bot_active = False
    await db.commit()
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    before = len(mock_client.sent)
    assert await _run(db, conv, mock_client, mock_ai) is None
    assert mock_client.sent[before:] == [] and mock_ai.calls == []

    m2, conv2 = await _citizen(db, bakirkoy)
    await _inbound(db, m2, conv2, "  Görevli! ")
    assert await _run(db, conv2, mock_client, mock_ai) is None
    assert (await db.get(Conversation, conv2.id)).bot_active is False
    assert _bodies(mock_client, before) == [HANDOFF_TEXT]
    assert mock_ai.calls == []
    notes = await _notifications(db, bakirkoy["admin"])
    assert len(notes) == 1 and notes[0].link == f"/gelen-kutusu?k={conv2.id}"


# ------------------------------------------------------------------ hata yolları
async def test_ai_failure_and_budget_fall_back_to_review(db, bakirkoy, mock_client, mock_ai, monkeypatch):
    async def boom(**kw):
        raise AiError("servis yok")

    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    monkeypatch.setattr(mock_ai, "complete_json", boom)
    before = len(mock_client.sent)
    c = await _run(db, conv, mock_client, mock_ai)
    bodies = _bodies(mock_client, before)
    assert len(bodies) == 1 and bodies[0].startswith(INTRO_TEXT) and bodies[0].endswith(ACK_TEXT)
    c = await db.get(Complaint, c.id)
    assert c.needs_review is True and c.review_reason == "Yapay zekâ cevap veremedi"
    assert len(await _notifications(db, bakirkoy["admin"])) == 1
    monkeypatch.undo()

    # Bütçe dolu: yapay zekâ hiç çağrılmaz (test veritabanında başka testlerin harcaması olabilir)
    monkeypatch.setattr(get_settings(), "ai_monthly_budget_usd", await month_spend(db))
    m2, conv2 = await _citizen(db, bakirkoy)
    await _inbound(db, m2, conv2, COMPLAINT_TEXT)
    before = len(mock_client.sent)
    c2 = await _run(db, conv2, mock_client, mock_ai)
    assert mock_ai.calls == [] and _bodies(mock_client, before)[0].endswith(ACK_TEXT)
    c2 = await db.get(Complaint, c2.id)
    assert c2.needs_review is True and c2.review_reason == "Yapay zekâ harcama sınırına ulaşıldı"


async def test_unknown_authority_id_is_ignored(db, bakirkoy, mock_client, mock_ai):
    own = Authority(name="Bakırköy Belediyesi", email="a@bakirkoy.example", province_id=34,
                    district_id=bakirkoy["district"].id, categories=["Temizlik ve çöp"])  # fmt: skip
    other = Authority(name="Çankaya", email="c@cankaya.example", province_id=6,
                      district_id=(await get_district(db, "Çankaya")).id)  # fmt: skip
    db.add_all([own, other])
    await db.commit()

    for aid, expected in ((str(uuid.uuid4()), None), ("uydurma", None), (str(other.id), None), (str(own.id), own.id)):
        m, conv = await _citizen(db, bakirkoy)
        await _inbound(db, m, conv, COMPLAINT_TEXT)
        mock_ai.next_response = _resp(authority_id=aid)
        c = await _run(db, conv, mock_client, mock_ai)
        assert (await db.get(Complaint, c.id)).authority_id == expected, aid
    # Yapay zekâya yalnızca kapsamdaki aktif merciler gösterilir
    assert str(own.id) in mock_ai.calls[-1]["user"] and str(other.id) not in mock_ai.calls[-1]["user"]


async def test_neighborhood_and_confidence_are_normalized(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    mock_ai.next_response = _resp(category="Diğer", neighborhood="yeşilköy mahallesi", confidence=7)
    c = await _run(db, conv, mock_client, mock_ai)
    c = await db.get(Complaint, c.id)
    assert c.category == "Diğer" and c.neighborhood == "Yeşilköy" and c.ai_confidence == 1.0


async def test_ai_sees_no_personal_data(db, bakirkoy, mock_client, mock_ai):
    phone = rand_phone()
    m, conv = await _citizen(db, bakirkoy, name="Ayşe Yılmaz", phone=phone)
    await _inbound(db, m, conv, f"Ben Ayşe Yılmaz, numaram {phone}, e-posta ayse@ornek.com. {COMPLAINT_TEXT}")
    mock_ai.next_response = _resp()
    await _run(db, conv, mock_client, mock_ai)
    call = mock_ai.calls[0]
    for secret in ("Ayşe", "Yılmaz", "AYSE", phone, phone[-10:], "ayse@ornek.com"):
        assert secret not in call["user"] and secret not in call["system"], secret
    assert "Yeşilköy" in call["user"] and "[AD]" in call["user"] and "[TELEFON]" in call["user"]


async def test_system_prompt_has_no_promise_rule():
    from app.ai.prompts import ASSISTANT_SCHEMA, SYSTEM_PROMPT

    assert "Asla 'çözeceğiz', 'halledeceğiz' gibi söz vermeyin; 'ilettik, takip ediyoruz' deyin." in SYSTEM_PROMPT

    def walk(s):  # yapılandırılmış çıktı kuralları: her nesnede additionalProperties false, tüm alanlar zorunlu
        if s.get("type") == "object":
            assert s["additionalProperties"] is False and set(s["required"]) == set(s["properties"])
            for v in s["properties"].values():
                walk(v)
        for branch in s.get("anyOf", []):
            walk(branch)
        assert not {"minimum", "maximum", "minLength", "maxLength"} & set(s)

    walk(ASSISTANT_SCHEMA)


# ------------------------------------------------------------------ medya zamanlaması
async def test_late_media_is_added_to_complaint_evidence(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    photo = await _inbound(db, m, conv, kind=MessageType.IMAGE)  # asistan çalıştığında henüz indirilmemiş
    mock_ai.next_response = _resp()
    c = await _run(db, conv, mock_client, mock_ai)
    assert (await db.get(Complaint, c.id)).evidence_asset_ids == []

    buf = io.BytesIO()
    Image.new("RGB", (8, 8), "green").save(buf, "PNG")
    mock_client.media[photo.content["media_id"]] = (buf.getvalue(), "image/png")
    await tasks._fetch(db, photo.id, mock_client)
    await db.commit()
    db.expunge_all()
    asset_id = uuid.UUID((await db.get(Message, photo.id)).content["asset_id"])
    assert (await db.get(Complaint, c.id)).evidence_asset_ids == [asset_id]


# ------------------------------------------------------------------ webhook → kuyruk
async def test_flow_handled_messages_skip_assistant(client, db, assistant_queue):
    from app.seed.runner import seed_flows

    await seed_flows(db, await make_user(db, UserRole.SUPER_ADMIN))
    await db.commit()

    phone = rand_phone()
    await post_signed(client, wp.inbound_message(phone, text="durdur"))
    assert assistant_queue == []  # sistem akışı işledi
    await post_signed(client, wp.inbound_message(phone, text="merhaba"))
    assert assistant_queue == []  # yalnızca "merhaba" yazan akışa girer

    p2 = rand_phone()
    await post_signed(client, wp.inbound_message(p2, text="Merhaba, sokağımızda çöpler toplanmıyor"))
    await post_signed(client, wp.inbound_message(p2, kind="image", media_id="m-1", mime_type="image/png"))
    # İkinci mesaj bekleyen işe katılır; aynı konuşma için ikinci iş açılmaz
    assert len(assistant_queue) == 1
    conv_id, countdown = assistant_queue[0]
    assert countdown == assistant.ASSISTANT_DELAY_SEC
    conv = await db.get(Conversation, uuid.UUID(conv_id))
    assert conv is not None
    msgs = (await db.execute(select(Message).where(Message.conversation_id == conv.id))).scalars().all()
    assert all("handled_by_flow" not in mm.content for mm in msgs)


# ------------------------------------------------------------------ yapay zekâ çağrısı sürerken değişenler
def _during_call(mock_ai, monkeypatch, action, *, fail: bool = False):
    """Yapay zekâ çağrısı sırasında başka bir oturumda `action` çalıştırılır (görevli devralması vb.)."""
    original = mock_ai.complete_json

    async def wrapped(**kw):
        await action()
        if fail:
            raise AiError("servis yok")
        return await original(**kw)

    monkeypatch.setattr(mock_ai, "complete_json", wrapped)


async def test_staff_takeover_during_ai_call_blocks_send(
    db, sessionmaker_, bakirkoy, mock_client, mock_ai, monkeypatch
):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)

    async def take_over():  # inbox._stop_bot gibi
        async with sessionmaker_() as other:
            await other.execute(update(Conversation).where(Conversation.id == conv.id).values(bot_active=False))
            await other.commit()

    _during_call(mock_ai, monkeypatch, take_over)
    mock_ai.next_response = _resp(confidence=0.99)
    before = len(mock_client.sent)
    c = await _run(db, conv, mock_client, mock_ai)
    assert mock_client.sent[before:] == []
    c = await db.get(Complaint, c.id)
    assert c.needs_review is True and c.review_reason == REASON_STAFF_TOOK_OVER and c.draft_reply
    assert (await db.get(Conversation, conv.id)).assistant_intro_sent_at is None

    # Yapay zekâ hata verse de alındı mesajı gitmez
    m2, conv2 = await _citizen(db, bakirkoy)
    await _inbound(db, m2, conv2, COMPLAINT_TEXT)

    async def take_over2():
        async with sessionmaker_() as other:
            await other.execute(update(Conversation).where(Conversation.id == conv2.id).values(bot_active=False))
            await other.commit()

    _during_call(mock_ai, monkeypatch, take_over2, fail=True)
    c2 = await _run(db, conv2, mock_client, mock_ai)
    assert mock_client.sent[before:] == [] and (await db.get(Complaint, c2.id)).needs_review is True


async def test_messages_processed_by_another_run_are_skipped(
    db, sessionmaker_, bakirkoy, mock_client, mock_ai, monkeypatch
):
    m, conv = await _citizen(db, bakirkoy)
    msg = await _inbound(db, m, conv, COMPLAINT_TEXT)

    async def other_run_finished():  # kilit süresi dolup ikinci iş aynı mesajları işlemiş
        async with sessionmaker_() as other:
            row = await other.get(Message, msg.id)
            row.content = {**row.content, "assistant_done": True}
            await other.commit()

    _during_call(mock_ai, monkeypatch, other_run_finished)
    mock_ai.next_response = _resp()
    before = len(mock_client.sent)
    assert await _run(db, conv, mock_client, mock_ai) is None
    assert mock_client.sent[before:] == []
    assert (await db.execute(select(Complaint).where(Complaint.member_id == m.id))).first() is None


async def test_empty_reply_has_clear_review_reason(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, COMPLAINT_TEXT)
    mock_ai.next_response = _resp(reply_text="  ")
    c = await _run(db, conv, mock_client, mock_ai)
    assert (await db.get(Complaint, c.id)).review_reason == REASON_NO_REPLY


# ------------------------------------------------------------------ açık şikâyete ekleme kuralı
async def _two_rounds(db, bakirkoy, mock_client, mock_ai, first: dict, second: dict, *, age_hours: float = 0):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, "ilk mesaj")
    mock_ai.next_response = _resp(**first)
    c1 = await _run(db, conv, mock_client, mock_ai)
    if age_hours:
        await db.execute(
            update(Complaint)
            .where(Complaint.id == c1.id)
            .values(created_at=datetime.now(UTC) - timedelta(hours=age_hours))
        )
        await db.commit()
    await _inbound(db, m, conv, "ikinci mesaj")
    mock_ai.next_response = _resp(**second)
    c2 = await _run(db, conv, mock_client, mock_ai)
    rows = (await db.execute(select(Complaint).where(Complaint.member_id == m.id))).scalars().all()
    return c1, c2, rows


async def test_same_category_within_24h_reuses_complaint(db, bakirkoy, mock_client, mock_ai):
    c1, c2, rows = await _two_rounds(db, bakirkoy, mock_client, mock_ai, {}, {"summary": "Konteyner de kırık."})
    assert len(rows) == 1 and c1.id == c2.id and len(rows[0].message_ids) == 2


async def test_generic_category_is_upgraded_on_reuse(db, bakirkoy, mock_client, mock_ai):
    own = Authority(name="Bakırköy Temizlik", email="t@bakirkoy.example", province_id=34,
                    district_id=bakirkoy["district"].id)  # fmt: skip
    db.add(own)
    await db.commit()
    c1, c2, rows = await _two_rounds(
        db, bakirkoy, mock_client, mock_ai, {"category": "Diğer"}, {"authority_id": str(own.id)}
    )
    assert len(rows) == 1 and rows[0].category == "Temizlik ve çöp" and rows[0].authority_id == own.id


async def test_different_category_opens_new_complaint(db, bakirkoy, mock_client, mock_ai):
    c1, c2, rows = await _two_rounds(
        db, bakirkoy, mock_client, mock_ai, {}, {"category": "Elektrik ve aydınlatma", "summary": "Lamba yanmıyor."}
    )
    assert len(rows) == 2 and c1.id != c2.id
    assert {r.category for r in rows} == {"Temizlik ve çöp", "Elektrik ve aydınlatma"}


async def test_complaint_older_than_24h_is_not_reused(db, bakirkoy, mock_client, mock_ai):
    c1, c2, rows = await _two_rounds(db, bakirkoy, mock_client, mock_ai, {}, {}, age_hours=25)
    assert len(rows) == 2 and c1.id != c2.id


async def test_question_opens_no_complaint(db, bakirkoy, mock_client, mock_ai):
    m, conv = await _citizen(db, bakirkoy)
    await _inbound(db, m, conv, "Parti binanız nerede?")
    mock_ai.next_response = _resp(intent="question", reply_text="Bilgi için ilçe binamıza bekleriz.")
    before = len(mock_client.sent)
    assert await _run(db, conv, mock_client, mock_ai) is None
    assert len(_bodies(mock_client, before)) == 1  # güvenliyse cevap yine gider
    assert (await db.execute(select(Complaint).where(Complaint.member_id == m.id))).first() is None

    # Düşük güvenli soru: şikâyet açılmaz, bildirim konuşmaya bağlanır
    m2, conv2 = await _citizen(db, bakirkoy)
    await _inbound(db, m2, conv2, "Üyelik aidatı ne kadar?")
    mock_ai.next_response = _resp(intent="question", confidence=0.3)
    assert await _run(db, conv2, mock_client, mock_ai) is None
    notes = await _notifications(db, bakirkoy["admin"])
    assert [n.link for n in notes] == [f"/gelen-kutusu?k={conv2.id}"]


def test_neighborhood_only_from_official_list():
    """Mahalle alanına yalnızca ilçenin resmî listesindeki ad yazılır; liste yoksa ya da metin cümleyse boş kalır."""
    names = ["Yeşilköy", "Ataköy 7-8-9-10. Kısım"]
    assert assistant._canonical_neighborhood("yeşilköy mahallesi", names) == "Yeşilköy"
    assert assistant._canonical_neighborhood("Sokağımızdaki çöpler alınmıyor", names) is None
    assert assistant._canonical_neighborhood("Yeşilköy'de sokak lambası yanmıyor", None) is None
    assert assistant._canonical_neighborhood("Yeşilköy", None) is None
