"""Meta webhook formatında olay üreticileri — simülatör ve testler bunlarla gerçek webhook'u besler."""

from __future__ import annotations

import time
import uuid
from typing import Any, Literal

from app.core.config import get_settings


def _envelope(value: dict[str, Any]) -> dict[str, Any]:
    s = get_settings()
    phone_number_id = s.whatsapp_phone_number_id or "MOCK_PHONE_NUMBER_ID"
    value = {
        "messaging_product": "whatsapp",
        "metadata": {"display_phone_number": "908500000000", "phone_number_id": phone_number_id},
        **value,
    }
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": s.whatsapp_business_account_id or "MOCK_WABA_ID",
                "changes": [{"field": "messages", "value": value}],
            }
        ],
    }


def new_wamid() -> str:
    return f"wamid.SIM.{uuid.uuid4().hex}"


def inbound_message(
    phone: str,
    *,
    kind: Literal["text", "button_reply", "list_reply", "template_button", "image", "video"] = "text",
    text: str | None = None,
    reply_id: str | None = None,
    reply_title: str | None = None,
    context_wamid: str | None = None,
    media_id: str | None = None,
    mime_type: str | None = None,
    caption: str | None = None,
    profile_name: str = "Simülasyon Kullanıcısı",
    wamid: str | None = None,
    timestamp: int | None = None,
) -> dict[str, Any]:
    msg: dict[str, Any] = {
        "from": phone,
        "id": wamid or new_wamid(),
        "timestamp": str(timestamp or int(time.time())),
    }
    if kind == "text":
        msg |= {"type": "text", "text": {"body": text or ""}}
    elif kind == "button_reply":
        msg |= {
            "type": "interactive",
            "interactive": {"type": "button_reply", "button_reply": {"id": reply_id, "title": reply_title}},
        }
    elif kind == "list_reply":
        msg |= {
            "type": "interactive",
            "interactive": {"type": "list_reply", "list_reply": {"id": reply_id, "title": reply_title}},
        }
    elif kind == "template_button":
        # Şablondaki hızlı yanıt butonuna tıklama: Meta "button" tipinde gönderir
        msg |= {"type": "button", "button": {"payload": reply_id or reply_title, "text": reply_title}}
    elif kind in ("image", "video"):
        media: dict[str, Any] = {
            "id": media_id or f"sim-media-{uuid.uuid4().hex[:12]}",
            "mime_type": mime_type or ("image/jpeg" if kind == "image" else "video/mp4"),
        }
        if caption:
            media["caption"] = caption
        msg |= {"type": kind, kind: media}
    if context_wamid:
        msg["context"] = {"from": "908500000000", "id": context_wamid}
    return _envelope({"contacts": [{"profile": {"name": profile_name}, "wa_id": phone}], "messages": [msg]})


def status_update(
    wamid: str,
    status: Literal["sent", "delivered", "read", "failed"],
    recipient: str,
    *,
    timestamp: int | None = None,
    error_code: int = 131026,
    error_title: str = "Message undeliverable",
) -> dict[str, Any]:
    st: dict[str, Any] = {
        "id": wamid,
        "status": status,
        "timestamp": str(timestamp or int(time.time())),
        "recipient_id": recipient,
    }
    if status == "failed":
        st["errors"] = [{"code": error_code, "title": error_title, "message": error_title}]
    return _envelope({"statuses": [st]})
