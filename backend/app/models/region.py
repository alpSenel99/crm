from __future__ import annotations

from sqlalchemy import ForeignKey, Integer, SmallInteger, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base


class Province(Base):
    __tablename__ = "provinces"

    id: Mapped[int] = mapped_column(SmallInteger, primary_key=True, autoincrement=False)  # plaka kodu
    name: Mapped[str] = mapped_column(Text, unique=True)
    slug: Mapped[str] = mapped_column(Text, unique=True)

    districts: Mapped[list[District]] = relationship(back_populates="province", order_by="District.name")


class District(Base):
    __tablename__ = "districts"
    __table_args__ = (UniqueConstraint("province_id", "name", name="uq_districts_province_name"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    province_id: Mapped[int] = mapped_column(ForeignKey("provinces.id", ondelete="RESTRICT"), index=True)
    name: Mapped[str] = mapped_column(Text)

    province: Mapped[Province] = relationship(back_populates="districts")
