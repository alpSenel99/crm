from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import random_token, sha256_hex
from app.core.security import create_access_token
from app.models import RefreshToken, User
from app.services.audit import RequestMeta


class RefreshError(Exception):
    pass


def issue_access_token(user: User) -> tuple[str, int]:
    return create_access_token(
        user_id=user.id,
        role=user.role.value,
        province_id=user.province_id,
        district_id=user.district_id,
    )


async def issue_refresh_token(
    db: AsyncSession, user: User, meta: RequestMeta, family_id: uuid.UUID | None = None
) -> tuple[str, RefreshToken]:
    raw = random_token()
    token = RefreshToken(
        user_id=user.id,
        token_hash=sha256_hex(raw),
        family_id=family_id or uuid.uuid4(),
        expires_at=datetime.now(UTC) + timedelta(days=get_settings().refresh_token_ttl_days),
        ip=meta.ip,
        user_agent=(meta.user_agent or "")[:500] or None,
    )
    db.add(token)
    await db.flush()
    return raw, token


async def rotate_refresh_token(db: AsyncSession, raw: str, meta: RequestMeta) -> tuple[User, str, RefreshToken]:
    """Refresh token'ı döndürür. İptal edilmiş bir token tekrar kullanılırsa tüm aile iptal edilir."""
    now = datetime.now(UTC)
    token = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw)))
    ).scalar_one_or_none()
    if token is None:
        raise RefreshError("Geçersiz oturum.")
    if token.revoked_at is not None:
        await revoke_family(db, token.family_id)
        await db.commit()
        raise RefreshError("Oturum yeniden kullanım tespit edildi; tüm oturumlar kapatıldı.")
    if token.expires_at <= now:
        raise RefreshError("Oturum süresi doldu.")
    user = await db.get(User, token.user_id)
    if user is None or not user.is_active:
        raise RefreshError("Kullanıcı aktif değil.")

    new_raw, new_token = await issue_refresh_token(db, user, meta, family_id=token.family_id)
    token.revoked_at = now
    token.replaced_by_id = new_token.id
    return user, new_raw, new_token


async def revoke_family(db: AsyncSession, family_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.family_id == family_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def revoke_all_for_user(db: AsyncSession, user_id: uuid.UUID) -> None:
    await db.execute(
        update(RefreshToken)
        .where(RefreshToken.user_id == user_id, RefreshToken.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC))
    )


async def revoke_raw(db: AsyncSession, raw: str) -> None:
    token = (
        await db.execute(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw)))
    ).scalar_one_or_none()
    if token is not None:
        await revoke_family(db, token.family_id)
