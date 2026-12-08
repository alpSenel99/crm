from __future__ import annotations

import pyotp

from app.core.crypto import decrypt, encrypt

ISSUER = "Parti CRM"


def new_secret() -> str:
    return pyotp.random_base32()


def encrypt_secret(secret: str) -> bytes:
    return encrypt(secret)


def provisioning_uri(secret: str, email: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=email, issuer_name=ISSUER)


def verify_code(secret_enc: bytes | None, code: str | None) -> bool:
    if not secret_enc or not code:
        return False
    code = code.strip().replace(" ", "")
    if not code.isdigit() or len(code) != 6:
        return False
    return pyotp.TOTP(decrypt(secret_enc)).verify(code, valid_window=1)


def verify_code_plain(secret: str, code: str) -> bool:
    return pyotp.TOTP(secret).verify(code.strip(), valid_window=1)
