from __future__ import annotations

from datetime import UTC, datetime, timedelta

import jwt
from fastapi import APIRouter, HTTPException, Request, Response, status
from sqlalchemy import select

from app.api.deps import DB, CurrentUser, Meta
from app.core import totp
from app.core.config import get_settings
from app.core.security import (
    create_mfa_challenge_token,
    decode_mfa_challenge_token,
    hash_password,
    needs_rehash,
    validate_password_strength,
    verify_password,
)
from app.models import User
from app.models.enums import UserRole
from app.rbac.roles import ROLE_LABELS_TR, ROLE_PERMISSIONS
from app.schemas.auth import (
    LoginRequest,
    MeResponse,
    MfaLoginRequest,
    MfaRequiredResponse,
    MfaSetupRequiredResponse,
    PasswordChangeRequest,
    TokenResponse,
    TotpCodeRequest,
    TotpDisableRequest,
    TotpSetupResponse,
)
from app.services import audit
from app.services.audit import RequestMeta
from app.services.auth import (
    RefreshError,
    issue_access_token,
    issue_refresh_token,
    revoke_all_for_user,
    revoke_raw,
    rotate_refresh_token,
)

router = APIRouter(prefix="/auth", tags=["Kimlik Doğrulama"])

INVALID_CREDENTIALS = HTTPException(status.HTTP_401_UNAUTHORIZED, detail="E-posta veya parola hatalı.")
LOCKED = HTTPException(status.HTTP_423_LOCKED, detail="Çok sayıda hatalı deneme. Hesap geçici olarak kilitlendi.")
REFRESH_COOKIE_PATH = "/api/v1/auth"


def _set_refresh_cookie(response: Response, raw: str) -> None:
    s = get_settings()
    response.set_cookie(
        key=s.refresh_cookie_name,
        value=raw,
        max_age=s.refresh_token_ttl_days * 86400,
        httponly=True,
        secure=s.is_production,
        samesite="strict",
        path=REFRESH_COOKIE_PATH,
    )


def _clear_refresh_cookie(response: Response) -> None:
    response.delete_cookie(get_settings().refresh_cookie_name, path=REFRESH_COOKIE_PATH)


async def _register_failure(db: DB, user: User, meta: RequestMeta, reason: str) -> None:
    s = get_settings()
    user.failed_login_count += 1
    if user.failed_login_count >= s.login_max_failed:
        user.locked_until = datetime.now(UTC) + timedelta(minutes=s.login_lock_minutes)
        user.failed_login_count = 0
    await audit.log(
        db,
        actor=user,
        action="auth.login_failed",
        entity_type="user",
        entity_id=user.id,
        after={"reason": reason},
        meta=meta,
    )
    await db.commit()


async def _complete_login(db: DB, user: User, response: Response, meta: RequestMeta) -> TokenResponse:
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = datetime.now(UTC)
    raw, _ = await issue_refresh_token(db, user, meta)
    await audit.log(db, actor=user, action="auth.login", entity_type="user", entity_id=user.id, meta=meta)
    await db.commit()
    _set_refresh_cookie(response, raw)
    access, ttl = issue_access_token(user)
    return TokenResponse(access_token=access, expires_in=ttl)


def _is_locked(user: User) -> bool:
    return user.locked_until is not None and user.locked_until > datetime.now(UTC)


@router.post(
    "/login",
    response_model=TokenResponse | MfaRequiredResponse | MfaSetupRequiredResponse,
    summary="E-posta + parola ile giriş",
)
async def login(body: LoginRequest, db: DB, response: Response, meta: Meta):
    user = (await db.execute(select(User).where(User.email == body.email))).scalar_one_or_none()
    if user is None:
        verify_password(body.password, None)  # zamanlama dengesi
        raise INVALID_CREDENTIALS
    if _is_locked(user):
        raise LOCKED
    if not user.is_active or not verify_password(body.password, user.password_hash):
        await _register_failure(db, user, meta, "bad_password" if user.is_active else "inactive")
        raise INVALID_CREDENTIALS

    if needs_rehash(user.password_hash):
        user.password_hash = hash_password(body.password)

    if user.totp_enabled:
        await db.commit()
        return MfaRequiredResponse(mfa_token=create_mfa_challenge_token(user.id))

    token = await _complete_login(db, user, response, meta)
    if user.role == UserRole.SUPER_ADMIN and get_settings().require_2fa_for_super_admin and not user.totp_enabled:
        return MfaSetupRequiredResponse(access_token=token.access_token, expires_in=token.expires_in)
    return token


@router.post("/login/mfa", response_model=TokenResponse, summary="İki aşamalı doğrulama kodu ile girişi tamamla")
async def login_mfa(body: MfaLoginRequest, db: DB, response: Response, meta: Meta):
    try:
        user_id = decode_mfa_challenge_token(body.mfa_token)
    except (jwt.PyJWTError, ValueError):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Doğrulama süresi doldu.") from None
    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise INVALID_CREDENTIALS
    if _is_locked(user):
        raise LOCKED
    if not totp.verify_code(user.totp_secret_enc, body.code):
        await _register_failure(db, user, meta, "bad_totp")
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Doğrulama kodu hatalı.")
    return await _complete_login(db, user, response, meta)


@router.post("/refresh", response_model=TokenResponse, summary="Access token yenile (refresh cookie ile)")
async def refresh(db: DB, request: Request, response: Response, meta: Meta):
    crm_refresh = request.cookies.get(get_settings().refresh_cookie_name)
    if not crm_refresh:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Oturum bulunamadı.")
    try:
        user, new_raw, _ = await rotate_refresh_token(db, crm_refresh, meta)
    except RefreshError as e:
        _clear_refresh_cookie(response)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=str(e)) from None
    await db.commit()
    _set_refresh_cookie(response, new_raw)
    access, ttl = issue_access_token(user)
    return TokenResponse(access_token=access, expires_in=ttl)


@router.post("/logout", status_code=204, summary="Çıkış")
async def logout(db: DB, request: Request, response: Response, user: CurrentUser, meta: Meta):
    crm_refresh = request.cookies.get(get_settings().refresh_cookie_name)
    if crm_refresh:
        await revoke_raw(db, crm_refresh)
    await audit.log(db, actor=user, action="auth.logout", entity_type="user", entity_id=user.id, meta=meta)
    await db.commit()
    _clear_refresh_cookie(response)


@router.get("/me", response_model=MeResponse, summary="Oturumdaki kullanıcı, rolü ve izinleri")
async def me(user: CurrentUser):
    return MeResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=user.role,
        role_label=ROLE_LABELS_TR[user.role],
        province_id=user.province_id,
        province_name=user.province.name if user.province else None,
        district_id=user.district_id,
        district_name=user.district.name if user.district else None,
        totp_enabled=user.totp_enabled,
        permissions=sorted(p.value for p in ROLE_PERMISSIONS[user.role]),
    )


@router.post("/2fa/setup", response_model=TotpSetupResponse, summary="TOTP kurulumu başlat")
async def totp_setup(db: DB, user: CurrentUser):
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="İki aşamalı doğrulama zaten etkin.")
    secret = totp.new_secret()
    user.totp_secret_enc = totp.encrypt_secret(secret)
    await db.commit()
    return TotpSetupResponse(secret=secret, otpauth_uri=totp.provisioning_uri(secret, user.email))


@router.post("/2fa/verify", status_code=204, summary="TOTP kodunu doğrula ve etkinleştir")
async def totp_verify(body: TotpCodeRequest, db: DB, user: CurrentUser, meta: Meta):
    if user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="İki aşamalı doğrulama zaten etkin.")
    if not totp.verify_code(user.totp_secret_enc, body.code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Doğrulama kodu hatalı.")
    user.totp_enabled = True
    await audit.log(db, actor=user, action="auth.2fa_enabled", entity_type="user", entity_id=user.id, meta=meta)
    await db.commit()


@router.post("/2fa/disable", status_code=204, summary="TOTP'yi kapat (parola + kod gerekir)")
async def totp_disable(body: TotpDisableRequest, db: DB, user: CurrentUser, meta: Meta):
    if not user.totp_enabled:
        raise HTTPException(status.HTTP_409_CONFLICT, detail="İki aşamalı doğrulama etkin değil.")
    if user.role == UserRole.SUPER_ADMIN and get_settings().require_2fa_for_super_admin:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Merkez yöneticisi için 2FA zorunludur.")
    if not verify_password(body.password, user.password_hash) or not totp.verify_code(user.totp_secret_enc, body.code):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Parola veya doğrulama kodu hatalı.")
    user.totp_enabled = False
    user.totp_secret_enc = None
    await revoke_all_for_user(db, user.id)
    await audit.log(db, actor=user, action="auth.2fa_disabled", entity_type="user", entity_id=user.id, meta=meta)
    await db.commit()


@router.post("/password", status_code=204, summary="Kendi parolanı değiştir (diğer oturumlar kapanır)")
async def change_password(body: PasswordChangeRequest, db: DB, response: Response, user: CurrentUser, meta: Meta):
    if not verify_password(body.current_password, user.password_hash):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Mevcut parola hatalı.")
    if body.new_password == body.current_password:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Yeni parola eskisiyle aynı olamaz.")
    try:
        validate_password_strength(body.new_password)
    except ValueError as e:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=str(e)) from e
    user.password_hash = hash_password(body.new_password)
    # Parolayı bilen başka biri açık oturum tutuyorsa düşsün; bu tarayıcı yeni bir oturumla devam eder
    await revoke_all_for_user(db, user.id)
    raw, _ = await issue_refresh_token(db, user, meta)
    await audit.log(db, actor=user, action="auth.password_changed", entity_type="user", entity_id=user.id, meta=meta)
    await db.commit()
    _set_refresh_cookie(response, raw)
