from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models.complaint import COMPLAINT_CATEGORIES


def _check_categories(v: list[str] | None) -> list[str] | None:
    if v is None:
        return v
    bad = [c for c in v if c not in COMPLAINT_CATEGORIES]
    if bad:
        raise ValueError(f"Geçersiz kategori: {', '.join(bad)}")
    return list(dict.fromkeys(v))


class AuthorityIn(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    email: EmailStr
    categories: list[str] = Field(default_factory=list)
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool = True
    province_id: int | None = None
    district_id: int | None = None

    _cats = field_validator("categories")(_check_categories)


class AuthorityUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=200)
    email: EmailStr | None = None
    categories: list[str] | None = None
    notes: str | None = Field(default=None, max_length=2000)
    is_active: bool | None = None
    province_id: int | None = None
    district_id: int | None = None

    _cats = field_validator("categories")(_check_categories)


class AuthorityOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    email: str
    categories: list[str]
    notes: str | None
    is_active: bool
    province_id: int | None
    district_id: int | None
    created_at: datetime
    updated_at: datetime


class ComplaintCategoriesOut(BaseModel):
    categories: list[str]
