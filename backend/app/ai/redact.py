"""Yapay zekâ servisine gidecek metinden kişisel bilgilerin maskelenmesi.

Telefon, TC kimlik numarası (resmî sağlama algoritmasına uyan 11 hane), e-posta, TR IBAN ve
verilen ad/soyadlar yer tutucularla değiştirilir. Ad eşleşmesi büyük-küçük harfe ve Türkçe karakterlere
duyarsızdır ("AYSE", "ayşe", "Ayşe" hepsi eşleşir) ve yalnızca bütün kelimeleri yakalar.
"""

from __future__ import annotations

import re
import unicodedata

_IBAN = re.compile(r"(?<![0-9A-Za-z])TR\d{2}(?:[ ]?\d){22}(?!\d)", re.IGNORECASE)
_EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
_ELEVEN_DIGITS = re.compile(r"(?<!\d)\d{11}(?!\d)")
_SEP = r"[\s.-]?"
_PHONE = re.compile(
    rf"(?<![\d+])(?:\+?90{_SEP}|0{_SEP})?(?:\(\s*0?[2-5]\d{{2}}\s*\)|[2-5]\d{{2}}){_SEP}\d{{3}}{_SEP}\d{{2}}{_SEP}\d{{2}}(?!\d)"
    # Türkiye dışı uluslararası numaralar
    r"|(?<![\d+])\+\d{1,3}(?:[\s.-]?\d){7,12}(?!\d)"
)

# Ad karşılaştırması için harf başına (uzunluğu koruyan) katlama: küçük harf + Türkçe karakterler ASCII'ye
_FOLD = str.maketrans("İIıÇçĞğÖöŞşÜüÂâÎîÛû", "iiiccggoossuuaaiiuu")


def _fold(text: str) -> str:
    out = []
    for ch in text.translate(_FOLD):
        low = ch.lower()
        out.append(low if len(low) == 1 else ch)
    return "".join(out)


def is_valid_tc(number: str) -> bool:
    """TC kimlik no sağlaması: ilk hane 0 olamaz, 10. ve 11. haneler önceki hanelerden hesaplanır."""
    if len(number) != 11 or not number.isdigit() or number[0] == "0":
        return False
    d = [int(c) for c in number]
    odd = d[0] + d[2] + d[4] + d[6] + d[8]
    even = d[1] + d[3] + d[5] + d[7]
    return (odd * 7 - even) % 10 == d[9] and sum(d[:10]) % 10 == d[10]


def _name_tokens(names: list[str]) -> list[str]:
    tokens = {_fold(t) for n in names for t in unicodedata.normalize("NFC", n).split() if len(t) >= 2}
    return sorted(tokens, key=len, reverse=True)


def _mask_names(text: str, names: list[str]) -> str:
    tokens = _name_tokens(names)
    if not tokens:
        return text
    folded = _fold(text)
    # Önceki adımların yer tutucularına ("[TC]" gibi) dokunulmaz
    pattern = re.compile(r"(?<![\w\[])(?:" + "|".join(re.escape(t) for t in tokens) + r")(?![\w\]])")
    parts: list[str] = []
    last = 0
    for m in pattern.finditer(folded):
        parts.append(text[last : m.start()])
        parts.append("[AD]")
        last = m.end()
    parts.append(text[last:])
    return "".join(parts)


def redact(text: str, *, names: list[str]) -> str:
    text = unicodedata.normalize("NFC", text)
    text = _IBAN.sub("[IBAN]", text)
    text = _EMAIL.sub("[EPOSTA]", text)
    text = _ELEVEN_DIGITS.sub(lambda m: "[TC]" if is_valid_tc(m.group()) else m.group(), text)
    text = _PHONE.sub("[TELEFON]", text)
    return _mask_names(text, names)
