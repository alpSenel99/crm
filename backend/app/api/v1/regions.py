from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.models import District, Province
from app.rbac.scoping import scope_query
from app.schemas.common import DistrictOut, ProvinceOut
from app.services.regions_data import neighborhoods_for
from app.utils.turkish import tr_sort_key

router = APIRouter(prefix="/regions", tags=["Bölgeler"])


@router.get("/provinces", response_model=list[ProvinceOut], summary="İller (kullanıcı kapsamına göre)")
async def list_provinces(db: DB, user: CurrentUser):
    stmt = scope_query(select(Province), Province, user).order_by(Province.id)
    return (await db.execute(stmt)).scalars().all()


@router.get(
    "/provinces/{province_id}/districts",
    response_model=list[DistrictOut],
    summary="Bir ilin ilçeleri (kullanıcı kapsamına göre)",
)
async def list_districts(province_id: int, db: DB, user: CurrentUser):
    stmt = scope_query(select(District).where(District.province_id == province_id), District, user)
    rows = (await db.execute(stmt)).scalars().all()
    # Türkçe alfabetik sıralama (Ç, Ğ, İ, Ö, Ş, Ü doğru yerde)
    return sorted(rows, key=lambda d: _tr_sort_key(d.name))


_tr_sort_key = tr_sort_key  # geriye dönük ad


@router.get(
    "/districts/{district_id}/neighborhoods",
    response_model=list[str],
    summary="İlçenin mahalleleri (liste tanımlı değilse boş)",
)
async def list_neighborhoods(district_id: int, db: DB, user: CurrentUser):
    stmt = scope_query(select(District).where(District.id == district_id), District, user)
    district = (await db.execute(stmt)).scalar_one_or_none()
    if district is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="İlçe bulunamadı.")
    province = await db.get(Province, district.province_id)
    return neighborhoods_for(province.name, district.name) or []
