from __future__ import annotations

from fastapi import APIRouter
from sqlalchemy import select

from app.api.deps import DB, CurrentUser
from app.models import District, Province
from app.rbac.scoping import scope_query
from app.schemas.common import DistrictOut, ProvinceOut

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


_TR_ALPHABET = "abcçdefgğhıijklmnoöprsştuüvyz"
_TR_ORDER = {ch: i for i, ch in enumerate(_TR_ALPHABET)}


def _tr_sort_key(text: str) -> list[int]:
    from app.utils.turkish import tr_lower

    return [_TR_ORDER.get(ch, 100 + ord(ch)) for ch in tr_lower(text)]
