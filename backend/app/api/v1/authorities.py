"""Mercii rehberi: şikâyetlerin iletileceği kurumlar (CRUD, bölge kapsamlı)."""

from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select

from app.api.deps import DB, Meta, require
from app.models import Authority, District, User
from app.models.complaint import COMPLAINT_CATEGORIES
from app.rbac.roles import Perm
from app.rbac.scoping import region_contains, scope_query
from app.schemas.complaints import AuthorityIn, AuthorityOut, AuthorityUpdate, ComplaintCategoriesOut
from app.services import audit

router = APIRouter(prefix="/authorities", tags=["Merciler"])

Manager = Annotated[User, Depends(require(Perm.AUTHORITY_MANAGE))]

_FIELDS = ("name", "email", "categories", "notes", "is_active", "province_id", "district_id")


def _snapshot(a: Authority) -> dict:
    return {k: getattr(a, k) for k in _FIELDS}


async def _normalize_region(db: DB, province_id: int | None, district_id: int | None) -> tuple[int | None, int | None]:
    """İlçe verilmişse ili ilçeden türetir; uyuşmazlık veya bilinmeyen ilçe 422."""
    if district_id is None:
        return province_id, None
    district = await db.get(District, district_id)
    if district is None or (province_id is not None and district.province_id != province_id):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Seçilen ilçe bu ile ait değil.")
    return district.province_id, district_id


def _assert_writable(actor: User, province_id: int | None, district_id: int | None) -> None:
    if not region_contains(actor, province_id, district_id):
        detail = (
            "Bölgesiz (genel) mercii yalnızca merkez yöneticisi tarafından yönetilebilir."
            if province_id is None
            else "Bu bölge için mercii yönetme yetkiniz yok."
        )
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=detail)


async def _get(db: DB, actor: User, authority_id: uuid.UUID) -> Authority:
    stmt = scope_query(select(Authority).where(Authority.id == authority_id), Authority, actor)
    a = (await db.execute(stmt)).scalar_one_or_none()
    if a is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Mercii bulunamadı.")
    return a


@router.get("/categories", response_model=ComplaintCategoriesOut, summary="Şikâyet kategorileri")
async def categories(actor: Manager):
    return ComplaintCategoriesOut(categories=list(COMPLAINT_CATEGORIES))


@router.get("", response_model=list[AuthorityOut], summary="Merciler (bölge kapsamlı)")
async def list_authorities(db: DB, actor: Manager):
    stmt = scope_query(select(Authority), Authority, actor).order_by(Authority.name)
    return (await db.execute(stmt)).scalars().all()


@router.post("", response_model=AuthorityOut, status_code=201, summary="Mercii ekle")
async def create_authority(body: AuthorityIn, db: DB, actor: Manager, meta: Meta):
    province_id, district_id = await _normalize_region(db, body.province_id, body.district_id)
    _assert_writable(actor, province_id, district_id)
    a = Authority(
        name=body.name.strip(),
        email=str(body.email),
        categories=body.categories,
        notes=body.notes,
        is_active=body.is_active,
        province_id=province_id,
        district_id=district_id,
    )
    db.add(a)
    await db.flush()
    await audit.log(
        db,
        actor=actor,
        action="authority.create",
        entity_type="authority",
        entity_id=a.id,
        province_id=province_id,
        district_id=district_id,
        after=_snapshot(a),
        meta=meta,
    )
    await db.commit()
    await db.refresh(a)
    return a


@router.patch("/{authority_id}", response_model=AuthorityOut, summary="Mercii güncelle")
async def update_authority(authority_id: uuid.UUID, body: AuthorityUpdate, db: DB, actor: Manager, meta: Meta):
    a = await _get(db, actor, authority_id)
    _assert_writable(actor, a.province_id, a.district_id)
    before = _snapshot(a)
    data = body.model_dump(exclude_unset=True)
    for key in ("name", "email", "categories", "is_active"):
        if key in data and data[key] is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, detail=f"{key} boş olamaz.")
    if "province_id" in data or "district_id" in data:
        province_id, district_id = await _normalize_region(
            db,
            data.get("province_id", a.province_id),
            data.get("district_id", a.district_id),
        )
        _assert_writable(actor, province_id, district_id)
        a.province_id, a.district_id = province_id, district_id
    for key in ("name", "email", "categories", "notes", "is_active"):
        if key in data:
            setattr(a, key, str(data[key]).strip() if key == "name" else data[key])
    await audit.log(
        db,
        actor=actor,
        action="authority.update",
        entity_type="authority",
        entity_id=a.id,
        province_id=a.province_id,
        district_id=a.district_id,
        before=before,
        after=_snapshot(a),
        meta=meta,
    )
    await db.commit()
    await db.refresh(a)
    return a
