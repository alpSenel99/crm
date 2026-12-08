"""Şablon değişkenlerini (ör. {{uye_adi}}) üye alanlarıyla eşleştirme.

variable_mapping örneği: {"uye_adi": "member.full_name", "ilce": "member.district.name", "tarih": "campaign.static"}
- member.* kaynakları üyeden otomatik doldurulur
- campaign.static / static / event.* kaynakları gönderimi başlatan tarafından `values` ile verilmelidir
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.models import Member

MEMBER_SOURCES: dict[str, Callable[[Member], Any]] = {
    "member.full_name": lambda m: m.full_name,
    "member.first_name": lambda m: (m.full_name or "").split(" ")[0],
    "member.district.name": lambda m: m.district.name if m.district else None,
    "member.province.name": lambda m: m.province.name if m.province else None,
    "member.membership_no": lambda m: m.membership_no,
    "member.role_title": lambda m: m.role_title,
}
STATIC_SOURCES = {"static", "campaign.static", "event.name", "event.date", "event.time", "event.location"}
ALLOWED_SOURCES = set(MEMBER_SOURCES) | STATIC_SOURCES

# Arayüzdeki eşleştirme ekranı için Türkçe etiketler
SOURCE_LABELS_TR = {
    "member.full_name": "Üye adı soyadı",
    "member.first_name": "Üye adı",
    "member.district.name": "Üyenin ilçesi",
    "member.province.name": "Üyenin ili",
    "member.membership_no": "Üyelik numarası",
    "member.role_title": "Görev",
    "static": "Sabit değer",
    "campaign.static": "Kampanyada girilecek değer",
    "event.name": "Etkinlik adı",
    "event.date": "Etkinlik tarihi",
    "event.time": "Etkinlik saati",
    "event.location": "Etkinlik yeri",
}


class VariableResolutionError(ValueError):
    def __init__(self, errors: list[str]) -> None:
        super().__init__("; ".join(errors))
        self.errors = errors


def validate_mapping(mapping: dict[str, str], variables: list[str]) -> list[str]:
    errors = []
    for var in variables:
        if var not in mapping:
            errors.append(f"'{var}' değişkeni için kaynak seçilmedi.")
    for var, source in mapping.items():
        if source not in ALLOWED_SOURCES:
            errors.append(f"'{var}' için geçersiz kaynak: '{source}'.")
    return errors


def resolve_variables(
    mapping: dict[str, str], variables: list[str], member: Member, values: dict[str, Any] | None = None
) -> dict[str, str]:
    """Değişken → metin sözlüğü. `values` içinde verilen değer her zaman önceliklidir."""
    values = values or {}
    out: dict[str, str] = {}
    errors = []
    for var in variables:
        if var in values and values[var] not in (None, ""):
            out[var] = str(values[var])
            continue
        source = mapping.get(var)
        getter = MEMBER_SOURCES.get(source or "")
        value = getter(member) if getter else None
        if value in (None, ""):
            errors.append(f"'{var}' değişkeni için değer bulunamadı (kaynak: {source or 'tanımsız'}).")
        else:
            out[var] = str(value)
    if errors:
        raise VariableResolutionError(errors)
    return out
