from __future__ import annotations

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, Meta, require
from app.core.security import hash_password, validate_password_strength
from app.models import User
from app.models.enums import UserRole
from app.rbac.roles import Perm
from app.rbac.scoping import scope_query
from app.schemas.common import Page, UserCreate, UserOut, UserUpdate
from app.services import audit
from app.services.auth import revoke_all_for_user
from app.services.users import UserRuleError, assert_can_manage, resolve_region, snapshot
from app.utils.phone import normalize_phone

router = APIRouter(prefix="/users", tags=["Panel Kullanıcıları"])

Reader = Annotated[User, Depends(require(Perm.USER_READ))]
Manager = Annotated[User, Depends(require(Perm.USER_MANAGE))]


def _rule_error(e: UserRuleError) -> HTTPException:
    return HTTPException(e.status_code, detail=str(e))


async def _get_scoped(db: DB, actor: User, user_id: uuid.UUID) -> User:
    stmt = scope_query(select(User).where(User.id == user_id), User, actor)
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Kullanıcı bulunamadı.")
    return user


@router.get("", response_model=Page[UserOut], summary="Kullanıcıları listele (bölge kapsamlı)")
async def list_users(
    db: DB,
    actor: Reader,
    role: UserRole | None = None,
    q: str | None = Query(default=None, max_length=100),
    limit: int = Query(default=50, le=200),
    offset: int = Query(default=0, ge=0),
):
    stmt = scope_query(select(User), User, actor)
    if role:
        stmt = stmt.where(User.role == role)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(User.full_name.ilike(like) | User.email.ilike(like))
    total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
    rows = (await db.execute(stmt.order_by(User.full_name).limit(limit).offset(offset))).scalars().all()
    return Page(items=[UserOut.model_validate(u) for u in rows], total=total, limit=limit, offset=offset)


@router.get("/{user_id}", response_model=UserOut)
async def get_user(user_id: uuid.UUID, db: DB, actor: Reader):
    return await _get_scoped(db, actor, user_id)


@router.post("", response_model=UserOut, status_code=201, summary="Kullanıcı oluştur")
async def create_user(body: UserCreate, db: DB, actor: Manager, meta: Meta):
    try:
        validate_password_strength(body.password)
        province_id, district_id = await resolve_region(db, body.role, body.province_id, body.district_id)
        assert_can_manage(actor, body.role, province_id, district_id)
    except UserRuleError as e:
        raise _rule_error(e) from None
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(e)) from None

    user = User(
        email=body.email,
        full_name=body.full_name.strip(),
        password_hash=hash_password(body.password),
        role=body.role,
        province_id=province_id,
        district_id=district_id,
        phone=normalize_phone(body.phone) if body.phone else None,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError:
        await db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, detail="Bu e-posta adresi zaten kayıtlı.") from None
    await audit.log(
        db,
        actor=actor,
        action="user.create",
        entity_type="user",
        entity_id=user.id,
        province_id=province_id,
        district_id=district_id,
        after=snapshot(user),
        meta=meta,
    )
    await db.commit()
    await db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserOut, summary="Kullanıcı güncelle")
async def update_user(user_id: uuid.UUID, body: UserUpdate, db: DB, actor: Manager, meta: Meta):
    target = await _get_scoped(db, actor, user_id)
    is_self = target.id == actor.id
    before = snapshot(target)

    try:
        if not is_self:
            assert_can_manage(actor, target.role, target.province_id, target.district_id)

        region_change = body.role is not None or body.province_id is not None or body.district_id is not None
        if region_change:
            if is_self:
                raise UserRuleError("Kendi rolünüzü veya bölgenizi değiştiremezsiniz.", 403)
            new_role = body.role or target.role
            province_id, district_id = await resolve_region(
                db,
                new_role,
                body.province_id if body.province_id is not None else target.province_id,
                body.district_id if body.district_id is not None else target.district_id,
            )
            assert_can_manage(actor, new_role, province_id, district_id)
            target.role, target.province_id, target.district_id = new_role, province_id, district_id

        if body.is_active is not None:
            if is_self:
                raise UserRuleError("Kendi hesabınızı pasifleştiremezsiniz.", 403)
            target.is_active = body.is_active
        if body.password is not None:
            validate_password_strength(body.password)
            target.password_hash = hash_password(body.password)
    except UserRuleError as e:
        raise _rule_error(e) from None
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(e)) from None

    if body.full_name is not None:
        target.full_name = body.full_name.strip()
    if body.phone is not None:
        target.phone = normalize_phone(body.phone)

    after = snapshot(target)
    security_change = (
        before["role"] != after["role"]
        or before["province_id"] != after["province_id"]
        or before["district_id"] != after["district_id"]
        or (before["is_active"] and not after["is_active"])
        or body.password is not None
    )
    if security_change:
        await revoke_all_for_user(db, target.id)

    action = (
        "user.role_change"
        if (before["role"], before["province_id"], before["district_id"])
        != (after["role"], after["province_id"], after["district_id"])
        else "user.update"
    )
    await audit.log(
        db,
        actor=actor,
        action=action,
        entity_type="user",
        entity_id=target.id,
        province_id=target.province_id,
        district_id=target.district_id,
        before=before,
        after=after | {"password_changed": body.password is not None},
        meta=meta,
    )
    await db.commit()
    await db.refresh(target)
    return target


@router.delete("/{user_id}", status_code=204, summary="Kullanıcıyı pasifleştir")
async def deactivate_user(user_id: uuid.UUID, db: DB, actor: Manager, meta: Meta):
    target = await _get_scoped(db, actor, user_id)
    if target.id == actor.id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Kendi hesabınızı pasifleştiremezsiniz.")
    try:
        assert_can_manage(actor, target.role, target.province_id, target.district_id)
    except UserRuleError as e:
        raise _rule_error(e) from None
    before = snapshot(target)
    target.is_active = False
    await revoke_all_for_user(db, target.id)
    await audit.log(
        db,
        actor=actor,
        action="user.deactivate",
        entity_type="user",
        entity_id=target.id,
        province_id=target.province_id,
        district_id=target.district_id,
        before=before,
        after=snapshot(target),
        meta=meta,
    )
    await db.commit()
