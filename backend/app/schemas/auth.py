from __future__ import annotations

import uuid
from typing import Literal

from pydantic import BaseModel, EmailStr, Field

from app.models.enums import UserRole


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=256)


class MfaLoginRequest(BaseModel):
    mfa_token: str
    code: str = Field(min_length=6, max_length=8)


class TokenResponse(BaseModel):
    status: Literal["ok"] = "ok"
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    expires_in: int


class MfaRequiredResponse(BaseModel):
    status: Literal["mfa_required"] = "mfa_required"
    mfa_token: str


class MfaSetupRequiredResponse(BaseModel):
    """SUPER_ADMIN için 2FA zorunlu ama henüz kurulmamış."""

    status: Literal["mfa_setup_required"] = "mfa_setup_required"
    access_token: str
    expires_in: int


class MeResponse(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: UserRole
    role_label: str
    province_id: int | None
    province_name: str | None
    district_id: int | None
    district_name: str | None
    totp_enabled: bool
    permissions: list[str]


class TotpSetupResponse(BaseModel):
    secret: str
    otpauth_uri: str


class TotpCodeRequest(BaseModel):
    code: str = Field(min_length=6, max_length=8)


class TotpDisableRequest(BaseModel):
    password: str
    code: str = Field(min_length=6, max_length=8)


class PasswordChangeRequest(BaseModel):
    current_password: str
    new_password: str = Field(max_length=200)
