"""Meta WhatsApp Cloud API istemcisi.

`CloudApiClient` resmî Graph API'ye istek atar; `MockClient` (WHATSAPP_MOCK_MODE=true) hiçbir dış
isteğe çıkmaz, sahte wamid/media_id üretir. Gönderilen mesajların veritabanına kaydı istemcide değil
`app.services.messaging` katmanında yapılır; böylece iki mod da aynı şekilde loglanır.
"""

from __future__ import annotations

import asyncio
import logging
import random
import uuid
from dataclasses import dataclass
from typing import Any, Protocol

import httpx

from app.core.config import Settings, get_settings
from app.whatsapp.errors import WhatsAppApiError

log = logging.getLogger("app.whatsapp")


@dataclass(slots=True)
class SendResult:
    wamid: str
    raw: dict[str, Any]
    is_mock: bool


class WhatsAppClient(Protocol):
    is_mock: bool

    async def send_message(self, payload: dict[str, Any]) -> SendResult: ...

    async def upload_media(self, data: bytes, mime_type: str, filename: str) -> str: ...

    async def download_media(self, media_id: str) -> tuple[bytes, str]: ...

    async def upload_template_example(self, data: bytes, mime_type: str, filename: str) -> str: ...

    async def submit_template(self, template: dict[str, Any]) -> dict[str, Any]: ...

    async def get_template_status(self, name: str, language: str) -> dict[str, Any] | None: ...


def _parse_error(resp: httpx.Response) -> WhatsAppApiError:
    try:
        err = resp.json().get("error", {})
    except ValueError:
        err = {}
    message = err.get("error_user_msg") or err.get("message") or f"HTTP {resp.status_code}"
    return WhatsAppApiError(message, code=err.get("code"), status_code=resp.status_code, details=err)


class CloudApiClient:
    is_mock = False

    def __init__(self, settings: Settings, http: httpx.AsyncClient | None = None) -> None:
        if not (settings.whatsapp_access_token and settings.whatsapp_phone_number_id):
            raise RuntimeError("WHATSAPP_ACCESS_TOKEN ve WHATSAPP_PHONE_NUMBER_ID .env içinde tanımlanmalıdır.")
        self.s = settings
        self.base = f"{settings.whatsapp_graph_base_url.rstrip('/')}/{settings.whatsapp_api_version}"
        self._http = http or httpx.AsyncClient(timeout=settings.whatsapp_http_timeout_sec)

    @property
    def _auth(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.s.whatsapp_access_token}"}

    async def _request(self, method: str, url: str, **kwargs: Any) -> dict[str, Any]:
        """Geçici hatalarda (429/5xx/hız limiti kodları) üstel bekleme ile tekrar dener."""
        attempts = max(1, self.s.whatsapp_max_retries)
        headers = self._auth | kwargs.pop("headers", {})
        for attempt in range(1, attempts + 1):
            try:
                resp = await self._http.request(method, url, headers=headers, **kwargs)
            except httpx.TransportError as e:
                error = WhatsAppApiError(f"Ağ hatası: {type(e).__name__}", status_code=503)
            else:
                if resp.is_success:
                    return resp.json()
                error = _parse_error(resp)
            if not error.retryable or attempt == attempts:
                raise error
            delay = min(30.0, 0.5 * 2 ** (attempt - 1)) + random.uniform(0, 0.25)
            log.warning("WhatsApp API geçici hata (%s), %.1fs sonra tekrar: %s", error.code, delay, error)
            await asyncio.sleep(delay)
        raise AssertionError("unreachable")

    async def send_message(self, payload: dict[str, Any]) -> SendResult:
        data = await self._request("POST", f"{self.base}/{self.s.whatsapp_phone_number_id}/messages", json=payload)
        return SendResult(wamid=data["messages"][0]["id"], raw=data, is_mock=False)

    async def upload_media(self, data: bytes, mime_type: str, filename: str) -> str:
        res = await self._request(
            "POST",
            f"{self.base}/{self.s.whatsapp_phone_number_id}/media",
            data={"messaging_product": "whatsapp", "type": mime_type},
            files={"file": (filename, data, mime_type)},
        )
        return res["id"]

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        """Gelen medya: önce Graph'tan imzalı indirme adresi alınır, sonra dosya yetki başlığıyla indirilir.

        İmzalı adres ve erişim anahtarı loglara yazılmaz.
        """
        meta = await self._request("GET", f"{self.base}/{media_id}")
        url = meta.get("url")
        if not url:
            raise WhatsAppApiError("Medya adresi alınamadı.", status_code=404)
        try:
            resp = await self._http.get(url, headers=self._auth)
        except httpx.TransportError as e:
            raise WhatsAppApiError(f"Ağ hatası: {type(e).__name__}", status_code=503) from e
        if not resp.is_success:
            raise _parse_error(resp)
        return resp.content, meta.get("mime_type") or resp.headers.get("content-type", "")

    async def upload_template_example(self, data: bytes, mime_type: str, filename: str) -> str:
        """Şablon onayı için örnek medya: Resumable Upload API → header_handle."""
        if not self.s.whatsapp_app_id:
            raise WhatsAppApiError("Şablon örnek medyası için WHATSAPP_APP_ID tanımlanmalıdır.")
        session = await self._request(
            "POST",
            f"{self.base}/{self.s.whatsapp_app_id}/uploads",
            params={"file_name": filename, "file_length": len(data), "file_type": mime_type},
        )
        res = await self._request(
            "POST",
            f"{self.base}/{session['id']}",
            content=data,
            # Resumable Upload API "Bearer" yerine "OAuth" şemasını bekler
            headers={"Authorization": f"OAuth {self.s.whatsapp_access_token}", "file_offset": "0"},
        )
        return res["h"]

    async def submit_template(self, template: dict[str, Any]) -> dict[str, Any]:
        if not self.s.whatsapp_business_account_id:
            raise WhatsAppApiError("WHATSAPP_BUSINESS_ACCOUNT_ID tanımlanmalıdır.")
        return await self._request(
            "POST", f"{self.base}/{self.s.whatsapp_business_account_id}/message_templates", json=template
        )

    async def get_template_status(self, name: str, language: str) -> dict[str, Any] | None:
        res = await self._request(
            "GET",
            f"{self.base}/{self.s.whatsapp_business_account_id}/message_templates",
            params={"name": name, "fields": "id,name,language,status,category,rejected_reason"},
        )
        return next((t for t in res.get("data", []) if t.get("language") == language), None)


class MockClient:
    """Dış dünyaya hiçbir istek atmaz. Alıcı numarası mock başarısızlık son ekiyle bitiyorsa hata simüle eder."""

    is_mock = True

    def __init__(self, settings: Settings) -> None:
        self.s = settings
        self.sent: list[dict[str, Any]] = []  # testlerde incelemek için
        self.media: dict[str, tuple[bytes, str]] = {}  # media_id → (veri, mime_type); gelen medya simülasyonu

    async def send_message(self, payload: dict[str, Any]) -> SendResult:
        to = str(payload.get("to", ""))
        suffix = self.s.whatsapp_mock_fail_suffix
        if suffix and to.endswith(suffix):
            raise WhatsAppApiError(
                "Mesaj teslim edilemedi (mock: alıcı WhatsApp kullanmıyor).", code=131026, status_code=400
            )
        self.sent.append(payload)
        wamid = f"wamid.MOCK.{uuid.uuid4().hex}"
        return SendResult(
            wamid=wamid,
            raw={
                "messaging_product": "whatsapp",
                "contacts": [{"input": to, "wa_id": to}],
                "messages": [{"id": wamid}],
            },
            is_mock=True,
        )

    async def upload_media(self, data: bytes, mime_type: str, filename: str) -> str:
        return f"mock-media-{uuid.uuid4().hex[:16]}"

    async def download_media(self, media_id: str) -> tuple[bytes, str]:
        if media_id not in self.media:
            raise WhatsAppApiError("Medya bulunamadı (mock).", code=100, status_code=404)
        return self.media[media_id]

    async def upload_template_example(self, data: bytes, mime_type: str, filename: str) -> str:
        return f"mock-handle-{uuid.uuid4().hex[:16]}"

    async def submit_template(self, template: dict[str, Any]) -> dict[str, Any]:
        # Mock modda şablonlar anında onaylanmış kabul edilir
        return {"id": f"mock-tpl-{uuid.uuid4().hex[:12]}", "status": "APPROVED", "category": template.get("category")}

    async def get_template_status(self, name: str, language: str) -> dict[str, Any] | None:
        return {"name": name, "language": language, "status": "APPROVED"}


_client: WhatsAppClient | None = None


def get_whatsapp_client() -> WhatsAppClient:
    """FastAPI dependency / servis fabrikası. Testlerde `set_whatsapp_client` ile değiştirilebilir."""
    global _client
    if _client is None:
        s = get_settings()
        _client = MockClient(s) if s.whatsapp_mock_mode else CloudApiClient(s)
    return _client


def set_whatsapp_client(client: WhatsAppClient | None) -> None:
    global _client
    _client = client
