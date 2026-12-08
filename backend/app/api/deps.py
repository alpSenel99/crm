from __future__ import annotations

import uuid
from collections.abc import Callable, Coroutine
from typing import Annotated, Any

import jwt
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db
from app.models import User
from app.rbac.roles import Perm, has_permission
from app.services.audit import RequestMeta

_bearer = HTTPBearer(auto_error=False)

DB = Annotated[AsyncSession, Depends(get_db)]

UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Oturum geçersiz veya süresi dolmuş.",
    headers={"WWW-Authenticate": "Bearer"},
)


def request_meta(request: Request) -> RequestMeta:
    return RequestMeta(
        ip=request.client.host if request.client else None,
        user_agent=request.headers.get("user-agent"),
        request_id=getattr(request.state, "request_id", None),
    )


Meta = Annotated[RequestMeta, Depends(request_meta)]


async def get_current_user(db: DB, creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]) -> User:
    from app.core.security import decode_access_token

    if creds is None:
        raise UNAUTHORIZED
    try:
        payload = decode_access_token(creds.credentials)
        user_id = uuid.UUID(payload["sub"])
    except (jwt.PyJWTError, ValueError, KeyError):
        raise UNAUTHORIZED from None
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise UNAUTHORIZED
    # Rol/bölge token verildikten sonra değiştiyse eski token geçersizdir
    if (
        payload.get("role") != user.role.value
        or payload.get("prov") != user.province_id
        or payload.get("dist") != user.district_id
    ):
        raise UNAUTHORIZED
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require(perm: Perm) -> Callable[[User], Coroutine[Any, Any, User]]:
    async def _dep(user: CurrentUser) -> User:
        from app.core.config import get_settings
        from app.models.enums import UserRole

        if user.role == UserRole.SUPER_ADMIN and get_settings().require_2fa_for_super_admin and not user.totp_enabled:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                detail="Devam etmek için iki aşamalı doğrulamayı kurmanız gerekiyor.",
            )
        if not has_permission(user.role, perm):
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Bu işlem için yetkiniz yok.")
        return user

    return _dep
