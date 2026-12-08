from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import mask_phone
from app.models import AuditLog

SENSITIVE_KEYS = {"password", "password_hash", "totp_secret_enc", "totp_secret", "token", "token_hash"}


@dataclass(slots=True)
class RequestMeta:
    ip: str | None = None
    user_agent: str | None = None
    request_id: str | None = None


def sanitize(data: dict[str, Any] | None) -> dict[str, Any] | None:
    """Gizli alanları çıkarır, telefonları maskeler (denetim kaydında açık PII tutulmaz)."""
    if data is None:
        return None
    clean: dict[str, Any] = {}
    for k, v in data.items():
        if k in SENSITIVE_KEYS:
            clean[k] = "***"
        elif isinstance(v, str):
            clean[k] = mask_phone(v)
        elif isinstance(v, dict):
            clean[k] = sanitize(v)
        else:
            clean[k] = v
    return clean


async def log(
    db: AsyncSession,
    *,
    actor: Any | None,
    action: str,
    entity_type: str | None = None,
    entity_id: Any | None = None,
    province_id: int | None = None,
    district_id: int | None = None,
    before: dict[str, Any] | None = None,
    after: dict[str, Any] | None = None,
    meta: RequestMeta | None = None,
) -> AuditLog:
    """Denetim kaydı ekler. Commit çağıranın sorumluluğundadır (işlemle atomik olsun diye)."""
    meta = meta or RequestMeta()
    entry = AuditLog(
        actor_user_id=getattr(actor, "id", None),
        actor_role=str(getattr(actor, "role", "SYSTEM")),
        action=action,
        entity_type=entity_type,
        entity_id=str(entity_id) if entity_id is not None else None,
        province_id=province_id if province_id is not None else getattr(actor, "province_id", None),
        district_id=district_id if district_id is not None else getattr(actor, "district_id", None),
        before=sanitize(before),
        after=sanitize(after),
        ip=meta.ip,
        user_agent=(meta.user_agent or "")[:500] or None,
        request_id=meta.request_id,
    )
    db.add(entry)
    return entry
