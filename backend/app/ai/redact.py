"""Yapay zekâ servisine gidecek metinden kişisel bilgilerin maskelenmesi.

Telefon, TC kimlik numarası (resmî sağlama algoritmasına uyan 11 hane), e-posta, TR IBAN ve
verilen ad/soyadlar yer tutucularla değiştirilir. Ad eşleşmesi büyük-küçük harfe ve Türkçe karakterlere
duyarsızdır ("AYSE", "ayşe", "Ayşe" hepsi eşleşir); kelimenin başından yakalar, ekli hâlleri de kapsar.
"""

from __future__ import annotations

import re
import unicodedata

# Rakamlar arasında en fazla 3 ayırıcı (boşluk, nokta, tire, eğik çizgi) kabul edilir: "0555  111 22 33",
# "05 55 111 22 33", "TR33-0006-..." gibi yazımlar da yakalanır. Gizlilik kesinlikten önce gelir.
_S = r"[\s.\-/]{0,3}"


def _digits(n: int) -> str:
    return _S.join([r"\d"] * n)


_IBAN = re.compile(rf"(?<!\w)TR{_S}{_digits(24)}(?!\d)", re.IGNORECASE)
# Yerel kısımda Türkçe harfler de olabilir (\w Unicode harfleri kapsar)
_EMAIL = re.compile(r"[\w.%+\-]+@[\w\-]+(?:\.[\w\-]+)*\.[^\W\d_]{2,}")
_ELEVEN_DIGITS = re.compile(rf"(?<!\d){_digits(11)}(?!\d)")
_PHONE = re.compile(
    # Türkiye: isteğe bağlı +90 / 0 öneki, (0212) gibi parantezli alan kodu, 10 haneli numara
    rf"(?<![\d+])(?:\+?9{_S}0{_S}|0{_S})?(?:\(\s*(?:0{_S})?)?[2-5]{_S}\d{_S}\d(?:\s*\))?{_S}{_digits(7)}(?!\d)"
    # Türkiye dışı uluslararası numaralar
    rf"|(?<![\d+])\+\d(?:{_S}\d){{7,14}}(?!\d)"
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


MAX_SUFFIX = 5


def _name_tokens(names: list[str]) -> list[str]:
    tokens = {_fold(t) for n in names for t in unicodedata.normalize("NFC", n).split() if len(t) >= 2}
    return sorted(tokens, key=len, reverse=True)


def _token_pattern(token: str) -> str:
    # 3+ harfli ad parçası, ardından gelen en fazla 5 harflik ekle ("Ayşeye", "Yılmazlar") birlikte maskelenir;
    # sıradan bir kelimenin de maskelenmesi kabul edilen bir bedeldir. 2 harfliler yalnızca tam kelime eşleşir.
    return re.escape(token) + (rf"[^\W\d_]{{0,{MAX_SUFFIX}}}" if len(token) >= 3 else "")


def _mask_names(text: str, names: list[str]) -> str:
    tokens = _name_tokens(names)
    if not tokens:
        return text
    folded = _fold(text)
    # Önceki adımların yer tutucularına ("[TC]" gibi) dokunulmaz
    pattern = re.compile(r"(?<![\w\[])(?:" + "|".join(_token_pattern(t) for t in tokens) + r")(?![\w\]])")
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
    text = _ELEVEN_DIGITS.sub(lambda m: "[TC]" if is_valid_tc(re.sub(r"\D", "", m.group())) else m.group(), text)
    text = _PHONE.sub("[TELEFON]", text)
    return _mask_names(text, names)
