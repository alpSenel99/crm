"""Gelen fotoğraf/video: Meta'dan indirilip saklanır, mesaja asset_id yazılır."""

from __future__ import annotations

import io
import uuid
from pathlib import Path

import pytest
from PIL import Image

from app.core.config import get_settings
from app.models import MediaAsset, Message
from app.whatsapp import webhook_payloads as wp
from app.whatsapp.errors import WhatsAppApiError
from app.workers import tasks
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
