"""Yapay zekâ harcama kaydı ve aylık sınır.

Ay, İstanbul saatine göre takvim ayıdır. Maliyet kayıt anındaki fiyat ayarlarıyla hesaplanıp saklanır;
böylece fiyat ayarı sonradan değişse de geçmiş harcama değişmez.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.provider import AiBudgetExceeded, AiResult
from app.core.config import Settings, get_settings
from app.models.ai import AiUsage

ISTANBUL = ZoneInfo("Europe/Istanbul")


def month_start(now: datetime | None = None) -> datetime:
    """İçinde bulunulan ayın başlangıcı (İstanbul saatiyle ayın 1'i 00:00)."""
    local = (now or datetime.now(UTC)).astimezone(ISTANBUL)
    return local.replace(day=1, hour=0, minute=0, second=0, microsecond=0)


def cost_of(result: AiResult, s: Settings) -> Decimal:
    usd = (result.input_tokens * s.ai_price_in_per_mtok + result.output_tokens * s.ai_price_out_per_mtok) / 1_000_000
    return Decimal(str(round(usd, 6)))


async def record_usage(db: AsyncSession, result: AiResult, *, settings: Settings | None = None) -> None:
    s = settings or get_settings()
    db.add(
        AiUsage(
            model=s.ai_model,
            input_tokens=result.input_tokens,
            output_tokens=result.output_tokens,
            cost_usd=cost_of(result, s),
        )
    )
    # Commit çağırana aittir: harcama, aynı işteki diğer değişikliklerle birlikte kaydedilir
    await db.flush()


async def month_spend(db: AsyncSession, now: datetime | None = None) -> float:
    total = (
        await db.execute(
            select(func.coalesce(func.sum(AiUsage.cost_usd), 0)).where(AiUsage.created_at >= month_start(now))
        )
    ).scalar_one()
    return float(total)


async def ensure_budget(db: AsyncSession, *, settings: Settings | None = None) -> None:
    s = settings or get_settings()
    spent = await month_spend(db)
    if spent >= s.ai_monthly_budget_usd:
        raise AiBudgetExceeded(
            f"Bu ayın yapay zekâ harcama sınırına ulaşıldı (${spent:.2f} / ${s.ai_monthly_budget_usd:.2f})."
        )
