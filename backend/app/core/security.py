from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError

from app.core.config import get_settings

_hasher = PasswordHasher()  # Argon2id, kütüphane varsayılan parametreleri
JWT_ALG = "HS256"

# Zamanlama saldırısına karşı: kullanıcı yoksa da bir hash doğrulaması yapılır
_DUMMY_HASH = _hasher.hash("zamanlama-dengeleme-icin-sahte-parola")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


def validate_password_strength(password: str) -> None:
    if len(password) < 10:
        raise ValueError("Parola en az 10 karakter olmalıdır.")
    if password.isdigit() or password.isalpha():
        raise ValueError("Parola harf ve rakam/sembol içermelidir.")


def create_access_token(
    *, user_id: uuid.UUID, role: str, province_id: int | None, district_id: int | None
) -> tuple[str, int]:
    s = get_settings()
    now = datetime.now(UTC)
    ttl = timedelta(minutes=s.access_token_ttl_min)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "prov": province_id,
        "dist": district_id,
        "type": "access",
        "iat": now,
        "exp": now + ttl,
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(payload, s.secret_key, algorithm=JWT_ALG), int(ttl.total_seconds())


def decode_access_token(token: str) -> dict[str, Any]:
    payload = jwt.decode(
        token,
        get_settings().secret_key,
        algorithms=[JWT_ALG],
        options={"require": ["exp", "iat", "sub", "type"]},
    )
    if payload.get("type") != "access":
        raise jwt.InvalidTokenError("Yanlış token tipi")
    return payload


def create_mfa_challenge_token(user_id: uuid.UUID) -> str:
    """Parola doğru, TOTP bekleniyor: 5 dk geçerli ara token."""
    now = datetime.now(UTC)
    payload = {"sub": str(user_id), "type": "mfa", "iat": now, "exp": now + timedelta(minutes=5)}
    return jwt.encode(payload, get_settings().secret_key, algorithm=JWT_ALG)


def decode_mfa_challenge_token(token: str) -> uuid.UUID:
    payload = jwt.decode(token, get_settings().secret_key, algorithms=[JWT_ALG])
    if payload.get("type") != "mfa":
        raise jwt.InvalidTokenError("Yanlış token tipi")
    return uuid.UUID(payload["sub"])
