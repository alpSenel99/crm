"""Gelen fotoğraf/video: Meta'dan indirilip saklanır, mesaja asset_id yazılır."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import select

from app.core.config import get_settings
from app.models import MediaAsset, Message
from app.models.enums import UserRole
from app.whatsapp import webhook_payloads as wp
from app.whatsapp.errors import WhatsAppApiError
from app.workers import tasks
from tests.conftest import login, make_user
from tests.helpers import post_signed, rand_phone


def _png(color: str = "red") -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), color).save(buf, "PNG")
    return buf.getvalue()


@pytest.fixture
def queued(monkeypatch) -> list[str]:
    """Gerçek kuyruğa gitmek yerine .delay çağrılarını toplar."""
    calls: list[str] = []
    monkeypatch.setattr(tasks.fetch_inbound_media, "delay", lambda mid: calls.append(mid))
    return calls


async def _send(client, db, queued, media_id: str, mime: str = "image/png", kind: str = "image") -> uuid.UUID:
    r = await post_signed(client, wp.inbound_message(rand_phone(), kind=kind, media_id=media_id, mime_type=mime))
    assert r.status_code == 200 and r.json()["messages"] == 1
    db.expire_all()
    return uuid.UUID(queued[-1])


async def _fetch(db, message_id: uuid.UUID, mock_client) -> None:
    await tasks._fetch(db, message_id, mock_client)
    await db.commit()
    db.expire_all()


async def test_inbound_image_is_downloaded_and_stored(client, db, mock_client, queued):
    mock_client.media["mid-1"] = (_png(), "image/png")
    mid = await _send(client, db, queued, "mid-1")
    assert "asset_id" not in (await db.get(Message, mid)).content  # webhook yalnızca kuyruğa alır
    await _fetch(db, mid, mock_client)
    msg = await db.get(Message, mid)
    asset = await db.get(MediaAsset, msg.content["asset_id"])
    assert asset.mime_type == "image/png"
    assert asset.meta_media_id is None  # gelen medya Meta'ya yeniden yüklenmez
    assert (Path(get_settings().media_root) / asset.storage_path).exists()
    assert msg.content["media_id"] == "mid-1" and "media_error" not in msg.content


async def test_same_image_twice_reuses_asset(client, db, mock_client, queued):
    data = _png("blue")
    mock_client.media["a"] = (data, "image/png")
    mock_client.media["b"] = (data, "image/png")
    m1 = await _send(client, db, queued, "a")
    m2 = await _send(client, db, queued, "b")
    await _fetch(db, m1, mock_client)
    await _fetch(db, m2, mock_client)
    m1, m2 = await db.get(Message, m1), await db.get(Message, m2)
    assert m1.content["asset_id"] == m2.content["asset_id"]


async def test_missing_media_marks_error_without_losing_message(client, db, mock_client, queued):
    mid = await _send(client, db, queued, "yok-1")
    await _fetch(db, mid, mock_client)
    msg = await db.get(Message, mid)
    assert msg.content["media_error"] == "Dosya Meta'dan alınamadı (süresi dolmuş olabilir)."
    assert msg.content["media_id"] == "yok-1" and "asset_id" not in msg.content


async def test_unsupported_media_type_marks_error(client, db, mock_client, queued):
    mock_client.media["gif"] = (b"GIF89a" + b"\x00" * 20, "image/gif")
    mid = await _send(client, db, queued, "gif", mime="image/gif")
    await _fetch(db, mid, mock_client)
    msg = await db.get(Message, mid)
    assert "Desteklenmeyen" in msg.content["media_error"] and "asset_id" not in msg.content


async def test_transient_error_is_raised_for_retry(client, db, mock_client, queued):
    mid = await _send(client, db, queued, "gecici")

    async def boom(media_id):
        raise WhatsAppApiError("geçici", status_code=503)

    mock_client.download_media = boom
    with pytest.raises(WhatsAppApiError):
        await tasks._fetch(db, mid, mock_client)


async def test_webhook_enqueues_only_media_messages(client, db, queued):
    await post_signed(client, wp.inbound_message(rand_phone(), text="selam"))
    assert queued == []
    await post_signed(client, wp.inbound_message(rand_phone(), kind="video", media_id="v1", mime_type="video/mp4"))
    assert len(queued) == 1


async def test_final_failure_writes_media_error(client, db, mock_client, queued):
    mid = await _send(client, db, queued, "gecici")

    async def boom(media_id):
        raise OSError("disk dolu")  # beklenmeyen hata da geçici sayılır

    mock_client.download_media = boom
    err = await tasks._run_fetch(db, mid, mock_client, final=False)
    assert isinstance(err, OSError)
    db.expire_all()
    assert "media_error" not in (await db.get(Message, mid)).content

    assert await tasks._run_fetch(db, mid, mock_client, final=True) is None
    db.expire_all()
    assert (await db.get(Message, mid)).content["media_error"] == tasks.MEDIA_TEMP_FAILED


@pytest.mark.parametrize("retries,countdown", [(0, 30), (1, 60), (2, 120)])
def test_task_retries_with_exponential_countdown(monkeypatch, retries, countdown):
    class Retried(Exception):
        pass

    seen: dict = {}

    def fake_retry(*, exc, countdown):
        seen["countdown"] = countdown
        return Retried()

    monkeypatch.setattr(tasks, "_run_async", lambda fn: WhatsAppApiError("geçici", status_code=503))
    monkeypatch.setattr(tasks.fetch_inbound_media, "retry", fake_retry)
    result = tasks.fetch_inbound_media.apply(args=[str(uuid.uuid4())], retries=retries)
    assert result.failed() and seen["countdown"] == countdown


def test_task_final_attempt_does_not_retry(monkeypatch):
    finals: list[bool] = []

    def fake_run_async(fn):
        return None

    monkeypatch.setattr(tasks, "_run_async", fake_run_async)
    monkeypatch.setattr(tasks.fetch_inbound_media, "retry", lambda **kw: pytest.fail("tekrar denenmemeli"))
    res = tasks.fetch_inbound_media.apply(args=[str(uuid.uuid4())], retries=tasks.MEDIA_MAX_RETRIES)
    assert res.successful() and finals == []


# ------------------------------------------------------------------ kapsam ve kitaplık
async def test_inbound_asset_hidden_from_library_and_scoped_by_district(client, db, ctx, mock_client, queued):
    from app.models import Conversation, Member
    from tests.conftest import auth

    mock_client.media["scoped"] = (_png("green"), "image/png")
    phone = rand_phone()
    kadikoy_id, cankaya_id = ctx["kadikoy"].id, ctx["cankaya"].id
    db.add(Member(full_name="Kadıköylü", search_key="kadikoylu", phone=phone, province_id=34, district_id=kadikoy_id))
    await db.commit()
    r = await post_signed(client, wp.inbound_message(phone, kind="image", media_id="scoped", mime_type="image/png"))
    assert r.status_code == 200
    mid = uuid.UUID(queued[-1])
    await _fetch(db, mid, mock_client)
    asset_id = (await db.get(Message, mid)).content["asset_id"]
    assert (await db.get(MediaAsset, uuid.UUID(asset_id))).source == "inbound"
    conv = (
        await db.execute(select(Conversation).where(Conversation.id == (await db.get(Message, mid)).conversation_id))
    ).scalar_one()
    assert conv.district_id == kadikoy_id

    t = ctx["tokens"]
    listing = await client.get("/api/v1/media", headers=auth(t["super"]))
    assert asset_id not in {m["id"] for m in listing.json()}

    same = await client.get(f"/api/v1/media/{asset_id}/file", headers=auth(t["ilce_kad"]))
    assert same.status_code == 200 and same.headers["content-type"] == "image/png"
    assert (await client.get(f"/api/v1/media/{asset_id}/file", headers=auth(t["super"]))).status_code == 200
    other = await make_user(db, UserRole.DISTRICT_ADMIN, province_id=6, district_id=cankaya_id)
    other_token = await login(client, other.email)
    assert (await client.get(f"/api/v1/media/{asset_id}/file", headers=auth(other_token))).status_code == 404


async def test_dedup_does_not_cross_sources(db, mock_client):
    from app.services.media import store_media

    data = _png("yellow")
    inbound, _ = await store_media(
        db, mock_client, data, "x.png", created_by=None, source="inbound", upload_to_meta=False
    )
    staff, _ = await store_media(db, mock_client, data, "x.png", created_by=None)
    assert inbound.id != staff.id and staff.source == "staff"


async def test_fetch_keeps_changes_made_during_download(client, db, sessionmaker_, mock_client, queued, monkeypatch):
    """İndirme sürerken asistan mesajı işlerse (assistant_done) indirme sonucu bu işareti silmemeli."""
    mock_client.media["mid-race"] = (_png("purple"), "image/png")
    mid = await _send(client, db, queued, "mid-race")
    await db.get(Message, mid)  # mesaj bu oturumda önceden okunmuş (eski içerik)
    original = mock_client.download_media

    async def slow_download(media_id):
        async with sessionmaker_() as other:
            row = await other.get(Message, mid)
            row.content = {**row.content, "assistant_done": True}
            await other.commit()
        return await original(media_id)

    monkeypatch.setattr(mock_client, "download_media", slow_download)
    await _fetch(db, mid, mock_client)
    content = (await db.get(Message, mid)).content
    assert content["assistant_done"] is True and content["asset_id"]
