"""Türkçe'ye duyarlı harf dönüşümleri.

Python'un str.lower() fonksiyonu 'İ' harfini 'i̇' (i + birleşik nokta, iki kod noktası)
ve 'I' harfini 'i' yapar; Türkçe'de doğrusu 'İ'→'i', 'I'→'ı' olmalıdır.
"""

from __future__ import annotations

import re
import unicodedata

_LOWER_MAP = str.maketrans({"İ": "i", "I": "ı"})
_UPPER_MAP = str.maketrans({"i": "İ", "ı": "I"})
_SPACES = re.compile(r"\s+")


def tr_lower(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_LOWER_MAP).lower()


def tr_upper(text: str) -> str:
    return unicodedata.normalize("NFC", text).translate(_UPPER_MAP).upper()


def tr_title(text: str) -> str:
    return " ".join(tr_upper(w[:1]) + tr_lower(w[1:]) for w in _SPACES.split(text.strip()) if w)


def search_key(text: str) -> str:
    """Arama için normalize anahtar: Türkçe küçük harf + tekil boşluk."""
    return _SPACES.sub(" ", tr_lower(text).strip())


_ASCII_MAP = str.maketrans("çğıöşüÇĞİÖŞÜâîû", "cgiosuCGIOSUaiu")


def slugify(text: str) -> str:
    s = tr_lower(text).translate(_ASCII_MAP)
    s = re.sub(r"[^a-z0-9]+", "-", s)
    return s.strip("-")


_TR_ALPHABET = "abcçdefgğhıijklmnoöprsştuüvyz"
_TR_ORDER = {ch: i for i, ch in enumerate(_TR_ALPHABET)}


def tr_sort_key(text: str) -> list[int]:
    """Türk alfabesi sırası (Ç, Ğ, I, İ, Ö, Ş, Ü doğru yerde)."""
    return [_TR_ORDER.get(ch, 100 + ord(ch)) for ch in tr_lower(text)]
