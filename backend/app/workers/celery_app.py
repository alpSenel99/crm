"""Celery uygulaması ve beat zamanlaması. Görevler: app/workers/tasks.py"""

from __future__ import annotations

from celery import Celery

from app.core.config import get_settings
from app.core.monitoring import init_monitoring

settings = get_settings()

celery_app = Celery("parti_crm", broker=settings.redis_url, backend=settings.redis_url)
celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="Europe/Istanbul",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    broker_connection_retry_on_startup=True,
    include=["app.workers.tasks"],
    beat_schedule={
        # Zamanı gelen kampanyaları başlat + çalışan kampanyaların göndericisini canlı tut
        "kampanya-zamanlayici": {"task": "campaigns.dispatch_scheduled", "schedule": 30.0},
        # Yanıt beklerken süresi dolan karar ağacı oturumlarını kapat
        "akis-suresi-dolanlar": {"task": "flows.expire_runs", "schedule": 600.0},
        # Kuyruk, Meta hataları, yedek ve bağlantı kontrolü; sorun varsa merkez yöneticilerine bildirim
        "sistem-sagligi": {"task": "system.health_check", "schedule": 300.0},
    },
)


init_monitoring("worker")


@celery_app.task(name="system.ping")
def ping() -> str:
    return "pong"
