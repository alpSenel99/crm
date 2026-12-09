"""Meta WhatsApp bağlantı teşhisi.

Panelin "WhatsApp bağlantısı" sayfası için: hangi ayarların girildiği (değerleri asla döndürülmez),
Graph API'nin anahtarı kabul edip etmediği, geliştirme tünelinin adresi ve son webhook zamanı.
"""

from __future__ import annotations

from typing import Any

import httpx

from app.core.config import Settings

WEBHOOK_PATH = "/api/v1/webhooks/whatsapp"

# (.env anahtarı, Settings alanı, Türkçe açıklama, zorunlu mu)
CONFIG_KEYS: list[tuple[str, str, str, bool]] = [
    ("WHATSAPP_PHONE_NUMBER_ID", "whatsapp_phone_number_id", "Telefon numarası kimliği (Phone number ID)", True),
    (
        "WHATSAPP_BUSINESS_ACCOUNT_ID",
        "whatsapp_business_account_id",
        "WhatsApp işletme hesabı kimliği (WhatsApp Business Account ID)",
        True,
    ),
    ("WHATSAPP_ACCESS_TOKEN", "whatsapp_access_token", "Erişim anahtarı (access token)", True),
    ("WHATSAPP_APP_SECRET", "whatsapp_app_secret", "Uygulama gizli anahtarı (App secret)", True),
    ("WHATSAPP_VERIFY_TOKEN", "whatsapp_verify_token", "Webhook doğrulama kelimesi (verify token)", True),
    ("WHATSAPP_APP_ID", "whatsapp_app_id", "Uygulama kimliği (App ID); görselli şablonlar için", False),
]


def config_report(s: Settings) -> list[dict[str, Any]]:
    return [
        {"key": key, "label": label, "required": required, "set": bool(getattr(s, attr))}
        for key, attr, label, required in CONFIG_KEYS
    ]


def _meta_error(resp: httpx.Response) -> str:
    try:
        err = resp.json().get("error", {}) or {}
    except ValueError:
        err = {}
    code = err.get("code")
    if code == 190:
        return "Erişim anahtarı geçersiz ya da süresi dolmuş. Meta'dan yeni bir anahtar alıp .env dosyasına yazın."
    if code in (10, 200):
        return "Anahtarın gerekli izni yok (whatsapp_business_messaging ve whatsapp_business_management)."
    if code in (100, 803):
        return (
            "Kimlik bulunamadı ya da bu anahtar ona erişemiyor. "
            "Kimliğin ve anahtarın aynı uygulamadan alındığını kontrol edin."
        )
    return f"Meta hatası: {err.get('message') or f'HTTP {resp.status_code}'}"


async def _graph_get(http: httpx.AsyncClient, s: Settings, obj_id: str, fields: str) -> dict[str, Any]:
    url = f"{s.whatsapp_graph_base_url.rstrip('/')}/{s.whatsapp_api_version}/{obj_id}"
    try:
        resp = await http.get(
            url, params={"fields": fields}, headers={"Authorization": f"Bearer {s.whatsapp_access_token}"}
        )
    except httpx.HTTPError as e:
        return {"ok": False, "error": f"Meta'ya ulaşılamadı ({type(e).__name__}). İnternet bağlantısını kontrol edin."}
    if not resp.is_success:
        return {"ok": False, "error": _meta_error(resp)}
    return {"ok": True, **resp.json()}


async def check_graph(s: Settings, http: httpx.AsyncClient) -> dict[str, Any]:
    """Numara ve işletme hesabı Graph API'den okunabiliyor mu? Anahtar yoksa hiç istek atılmaz."""
    out: dict[str, Any] = {"phone": None, "account": None}
    if not s.whatsapp_access_token:
        return out
    if s.whatsapp_phone_number_id:
        r = await _graph_get(
            http,
            s,
            s.whatsapp_phone_number_id,
            "display_phone_number,verified_name,quality_rating,code_verification_status",
        )
        out["phone"] = {
            "ok": r["ok"],
            "error": r.get("error"),
            "display_phone_number": r.get("display_phone_number"),
            "verified_name": r.get("verified_name"),
            "quality_rating": r.get("quality_rating"),
        }
    if s.whatsapp_business_account_id:
        r = await _graph_get(http, s, s.whatsapp_business_account_id, "name")
        out["account"] = {"ok": r["ok"], "error": r.get("error"), "name": r.get("name")}
    return out


async def check_tunnel(s: Settings, http: httpx.AsyncClient) -> dict[str, Any]:
    """cloudflared hızlı tüneli açıksa genel adresini ve Meta'ya verilecek webhook adresini döndürür."""
    out: dict[str, Any] = {
        "configured": bool(s.tunnel_metrics_url),
        "running": False,
        "public_url": None,
        "webhook_url": None,
    }
    if not s.tunnel_metrics_url:
        return out
    try:
        resp = await http.get(f"{s.tunnel_metrics_url.rstrip('/')}/quicktunnel", timeout=2.0)
        host = resp.json().get("hostname") if resp.is_success else None
    except (httpx.HTTPError, ValueError):
        host = None
    if host:
        public = host if host.startswith("http") else f"https://{host}"
        out |= {"running": True, "public_url": public, "webhook_url": f"{public}{WEBHOOK_PATH}"}
    return out
