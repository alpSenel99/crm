from __future__ import annotations

import uuid

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import health
from app.api.v1.router import api_router
from app.core.config import get_settings
from app.core.logging import configure_logging
from app.core.monitoring import init_monitoring


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging()
    init_monitoring("api")

    app = FastAPI(
        title="Parti CRM API",
        description="WhatsApp Cloud API tabanlı üye yönetimi, duyuru ve karar ağacı platformu.",
        version="0.1.0",
        docs_url=None if settings.is_production else "/docs",
        redoc_url=None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.middleware("http")
    async def request_id_and_security_headers(request: Request, call_next):
        request.state.request_id = request.headers.get("x-request-id") or uuid.uuid4().hex
        response = await call_next(request)
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # pragma: no cover
        import logging

        logging.getLogger("app").exception("Beklenmeyen hata: %s", exc)
        return JSONResponse(status_code=500, content={"detail": "Beklenmeyen bir hata oluştu."})

    app.include_router(health.router)
    app.include_router(api_router)

    # Karar ağacı motoru gelen mesajları webhook servisinden dinler
    from app.flows.engine import on_inbound
    from app.services.webhook import register_inbound_hook

    register_inbound_hook(on_inbound)
    return app


app = create_app()
