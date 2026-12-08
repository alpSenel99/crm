"""Telefon numaralarını WhatsApp Cloud API'nin beklediği biçime (sadece rakam, ülke kodlu) getirir.

Örnek: '+90 (555) 111-22-33' -> '905551112233'
"""

from __future__ import annotations

import re

import phonenumbers

_NON_DIGIT = re.compile(r"\D")


def normalize_phone(raw: str | int | None, default_region: str = "TR") -> str | None:
    if raw is None:
        return None
    text = str(raw).strip()
    if not text:
        return None
    # Excel bazen numarayı 905551112233.0 olarak verir
    if re.fullmatch(r"\d+\.0", text):
        text = text[:-2]

    digits = _NON_DIGIT.sub("", text)
    if not digits:
        return None

    if text.startswith("+"):
        candidate = "+" + digits
    elif digits.startswith("00"):
        candidate = "+" + digits[2:]
    elif len(digits) == 12 and digits.startswith("90"):
        candidate = "+" + digits
    else:
        candidate = digits  # ulusal biçim: 05551112233 veya 5551112233

    try:
        parsed = phonenumbers.parse(candidate, default_region)
    except phonenumbers.NumberParseException:
        return None
    if not phonenumbers.is_valid_number(parsed):
        return None
    return phonenumbers.format_number(parsed, phonenumbers.PhoneNumberFormat.E164).lstrip("+")
