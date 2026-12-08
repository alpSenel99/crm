from __future__ import annotations

from fastapi import APIRouter, Response
from sqlalchemy import text

from app.api.deps import DB
from app.core.config import get_settings

router = APIRouter(tags=["Sistem"])


@router.get("/health", summary="Servis sağlık kontrolü (DB + Redis)")
async def health(db: DB, response: Response):
    checks: dict[str, str] = {}
    try:
        await db.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:  # noqa: BLE001
        checks["database"] = f"hata: {type(e).__name__}"
    try:
        import redis.asyncio as aioredis

        client = aioredis.from_url(get_settings().redis_url, socket_connect_timeout=2)
        await client.ping()
        await client.aclose()
        checks["redis"] = "ok"
    except Exception as e:  # noqa: BLE001
        checks["redis"] = f"hata: {type(e).__name__}"

    healthy = all(v == "ok" for v in checks.values())
    response.status_code = 200 if healthy else 503
    return {
        "status": "ok" if healthy else "degraded",
        "checks": checks,
        "whatsapp_mock_mode": get_settings().whatsapp_mock_mode,
    }
