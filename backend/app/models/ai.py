"""Yapay zekâ kullanım kayıtları (aylık harcama sınırı için)."""

from __future__ import annotations

from decimal import Decimal

from sqlalchemy import Index, Integer, Numeric, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, CreatedAt, UUIDPk


class AiUsage(UUIDPk, CreatedAt, Base):
    """Her yapay zekâ çağrısının token sayısı ve o anki fiyatlarla hesaplanan maliyeti."""

    __tablename__ = "ai_usage"
    __table_args__ = (Index("ix_ai_usage_created_at", text("created_at DESC")),)

    model: Mapped[str] = mapped_column(Text)
    input_tokens: Mapped[int] = mapped_column(Integer)
    output_tokens: Mapped[int] = mapped_column(Integer)
    cost_usd: Mapped[Decimal] = mapped_column(Numeric(12, 6))
