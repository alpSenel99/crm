"""İsteğe bağlı hata izleme (Sentry ya da kendi sunucunuzda GlitchTip).

SENTRY_DSN boşsa hiçbir şey yapılmaz ve paket yüklenmez. Doluysa yakalanmamış hatalar ve ERROR seviyesindeki
loglar gönderilir. KVKK gereği kişisel veri gönderilmez: istek gövdesi, çerezler, sorgu parametreleri ve
kullanıcı bilgisi atılır, mesaj metinlerindeki telefon numaraları maskelenir.
"""

from __future__ import annotations

from typing import Any

from app.core.config import get_settings
from app.core.logging import mask_phone

_SENSITIVE_HEADERS = {"authorization", "cookie", "x-hub-signature-256"}


def scrub_event(event: dict[str, Any], hint: dict[str, Any] | None = None) -> dict[str, Any]:
    req = event.get("request")
    if isinstance(req, dict):
        for k in ("data", "cookies", "query_string", "env"):
            req.pop(k, None)
        headers = req.get("headers")
        if isinstance(headers, dict):
            req["headers"] = {k: v for k, v in headers.items() if k.lower() not in _SENSITIVE_HEADERS}
    event.pop("user", None)
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        for k in ("message", "formatted"):
            if isinstance(logentry.get(k), str):
                logentry[k] = mask_phone(logentry[k])
        logentry.pop("params", None)
    for exc in (event.get("exception") or {}).get("values", []) or []:
        if isinstance(exc.get("value"), str):
            exc["value"] = mask_phone(exc["value"])
    return event


def init_monitoring(component: str) -> bool:
    s = get_settings()
    if not s.sentry_dsn:
        return False
    import sentry_sdk

    sentry_sdk.init(
        dsn=s.sentry_dsn,
        environment=s.app_env,
        send_default_pii=False,
        include_local_variables=False,
        traces_sample_rate=0.0,
        before_send=scrub_event,
    )
    sentry_sdk.set_tag("component", component)
    return True
