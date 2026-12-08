"""Panel kullanıcısı oluşturma/güncelleme kuralları (kim kimi, hangi bölgede yönetebilir)."""

from __future__ import annotations

from typing import Any

from sqlalchemy.ext.asyncio import AsyncSession

from app.models import District, Province, User
from app.models.enums import UserRole
from app.rbac.roles import MANAGEABLE_ROLES
from app.rbac.scoping import region_contains


class UserRuleError(Exception):
    def __init__(self, message: str, status_code: int = 400) -> None:
        super().__init__(message)
        self.status_code = status_code


async def resolve_region(
    db: AsyncSession, role: UserRole, province_id: int | None, district_id: int | None
) -> tuple[int | None, int | None]:
    """Role göre (il, ilçe) çiftini doğrular ve normalize eder."""
    if role == UserRole.SUPER_ADMIN:
        return None, None
    if role == UserRole.PROVINCE_ADMIN:
        if province_id is None:
            raise UserRuleError("İl sorumlusu için il seçilmelidir.")
        if await db.get(Province, province_id) is None:
            raise UserRuleError("Geçersiz il.")
        return province_id, None
    # DISTRICT_ADMIN / VOLUNTEER
    if district_id is None:
        raise UserRuleError("Bu rol için ilçe seçilmelidir.")
    district = await db.get(District, district_id)
    if district is None:
        raise UserRuleError("Geçersiz ilçe.")
    if province_id is not None and province_id != district.province_id:
        raise UserRuleError("Seçilen ilçe, seçilen ile ait değil.")
    return district.province_id, district.id


def assert_can_manage(actor: User, role: UserRole, province_id: int | None, district_id: int | None) -> None:
    if role not in MANAGEABLE_ROLES[actor.role]:
        raise UserRuleError("Bu rolde kullanıcı yönetme yetkiniz yok.", 403)
    if actor.role != UserRole.SUPER_ADMIN and not region_contains(actor, province_id, district_id):
        raise UserRuleError("Yetki alanınız dışındaki bir bölgeye kullanıcı atayamazsınız.", 403)


def snapshot(user: User) -> dict[str, Any]:
    return {
        "email": user.email,
        "full_name": user.full_name,
        "role": user.role.value if user.role else None,
        "province_id": user.province_id,
        "district_id": user.district_id,
        "is_active": user.is_active,
    }
