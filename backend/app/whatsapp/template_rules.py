"""Meta şablon (message template) yapı doğrulayıcısı.

Meta onayına gönderilmeden önce reddedilecek hataları yakalar. Sonuç: hatalar (engelleyici) ve
uyarılar (bilgilendirici). Sınırlar Meta WhatsApp Business Platform dokümantasyonuna göredir.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.whatsapp.payloads import extract_variables

NAME_RE = re.compile(r"^[a-z0-9_]{1,512}$")
NAMED_PARAM_RE = re.compile(r"^[a-z_][a-z0-9_]*$")

MAX_HEADER_TEXT = 60
MAX_BODY = 1024
MAX_FOOTER = 60
MAX_BUTTONS = 10
MAX_URL_BUTTONS = 2
MAX_PHONE_BUTTONS = 1
MAX_BUTTON_TEXT = 25
CAROUSEL_MIN_CARDS = 2
CAROUSEL_MAX_CARDS = 10
CAROUSEL_MAX_CARD_BUTTONS = 2
CAROUSEL_MAX_CARD_BODY = 160
MEDIA_FORMATS = {"IMAGE", "VIDEO", "DOCUMENT"}


@dataclass
class TemplateCheck:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    kind: str = "TEXT"
    variables: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def _by_type(components: list[dict[str, Any]], ctype: str) -> list[dict[str, Any]]:
    return [c for c in components if c.get("type") == ctype]


def _check_variables(text: str, fmt: str, where: str, res: TemplateCheck) -> list[str]:
    names = extract_variables(text)
    if fmt == "NAMED":
        for n in names:
            if not NAMED_PARAM_RE.match(n):
                res.errors.append(f"{where}: '{{{{{n}}}}}' geçersiz değişken adı (küçük harf, rakam, alt çizgi).")
    else:
        if any(not n.isdigit() for n in names):
            res.errors.append(f"{where}: POSITIONAL biçimde değişkenler {{{{1}}}}, {{{{2}}}} şeklinde olmalıdır.")
        elif names and sorted(int(n) for n in names) != list(range(1, len(names) + 1)):
            res.errors.append(f"{where}: değişkenler 1'den başlayıp ardışık olmalıdır.")
    stripped = (text or "").strip()
    if names and (stripped.startswith("{{") or stripped.endswith("}}")):
        res.errors.append(f"{where}: metin bir değişkenle başlayamaz veya bitemez (Meta reddeder).")
    return names


def _check_examples(comp: dict[str, Any], names: list[str], fmt: str, where: str, res: TemplateCheck) -> None:
    if not names:
        return
    example = comp.get("example") or {}
    key_named = "body_text_named_params" if comp.get("type") == "BODY" else "header_text_named_params"
    if fmt == "NAMED":
        given = {p.get("param_name") for p in example.get(key_named, [])}
        missing = [n for n in names if n not in given]
        if missing:
            res.errors.append(f"{where}: şu değişkenler için örnek değer eksik: {', '.join(missing)}.")
    else:
        key = "body_text" if comp.get("type") == "BODY" else "header_text"
        values = example.get(key) or []
        flat = values[0] if values and isinstance(values[0], list) else values
        if len(flat) < len(names):
            res.errors.append(f"{where}: her değişken için örnek değer verilmelidir.")


def _check_buttons(buttons: list[dict[str, Any]], where: str, res: TemplateCheck) -> list[str]:
    types = [b.get("type") for b in buttons]
    if len(buttons) > MAX_BUTTONS:
        res.errors.append(f"{where}: en fazla {MAX_BUTTONS} buton eklenebilir.")
    if types.count("URL") > MAX_URL_BUTTONS:
        res.errors.append(f"{where}: en fazla {MAX_URL_BUTTONS} URL butonu eklenebilir.")
    if types.count("PHONE_NUMBER") > MAX_PHONE_BUTTONS:
        res.errors.append(f"{where}: en fazla {MAX_PHONE_BUTTONS} telefon butonu eklenebilir.")
    # Meta: hızlı yanıt butonları birlikte gruplanmalı (araya URL/telefon girmemeli)
    qr_positions = [i for i, t in enumerate(types) if t == "QUICK_REPLY"]
    if qr_positions and qr_positions != list(range(qr_positions[0], qr_positions[-1] + 1)):
        res.errors.append(f"{where}: hızlı yanıt butonları art arda gruplanmalıdır.")
    for b in buttons:
        btype, text = b.get("type"), b.get("text", "")
        if btype not in ("QUICK_REPLY", "URL", "PHONE_NUMBER"):
            res.errors.append(f"{where}: desteklenmeyen buton tipi '{btype}'.")
        if not text or len(text) > MAX_BUTTON_TEXT:
            res.errors.append(f"{where}: buton metni 1-{MAX_BUTTON_TEXT} karakter olmalıdır: '{text}'.")
        if btype == "URL":
            url = b.get("url", "")
            if not url.startswith(("https://", "http://")):
                res.errors.append(f"{where}: '{text}' butonunun URL'si http(s) ile başlamalıdır.")
            url_vars = extract_variables(url)
            if url_vars:
                if url_vars != ["1"] or not url.rstrip().endswith("{{1}}"):
                    res.errors.append(f"{where}: URL değişkeni yalnızca sonda {{{{1}}}} olarak kullanılabilir.")
                if not b.get("example"):
                    res.errors.append(f"{where}: dinamik URL butonu için örnek değer gerekli.")
        if btype == "PHONE_NUMBER" and not b.get("phone_number"):
            res.errors.append(f"{where}: telefon butonu için numara gerekli.")
    return types


def _check_media_header(header: dict[str, Any], where: str, res: TemplateCheck, *, for_submission: bool) -> None:
    handle = (header.get("example") or {}).get("header_handle")
    if not handle:
        msg = f"{where}: medya başlığı için örnek medya (header_handle) yüklenmemiş."
        (res.errors if for_submission else res.warnings).append(msg)


def validate_template(tpl: dict[str, Any], *, for_submission: bool = False) -> TemplateCheck:
    """tpl: {"name", "category", "parameter_format", "components"}"""
    res = TemplateCheck()
    name = tpl.get("name", "")
    category = tpl.get("category")
    fmt = tpl.get("parameter_format", "NAMED")
    components: list[dict[str, Any]] = tpl.get("components") or []

    if not NAME_RE.match(name):
        res.errors.append("Şablon adı sadece küçük harf, rakam ve alt çizgi içerebilir (ör. ilce_toplanti_daveti).")
    if category not in ("MARKETING", "UTILITY", "AUTHENTICATION"):
        res.errors.append("Kategori MARKETING, UTILITY veya AUTHENTICATION olmalıdır.")
    if category == "AUTHENTICATION":
        res.errors.append("AUTHENTICATION şablonları Meta'nın sabit formatını kullanır; bu panelden oluşturulamaz.")
    if fmt not in ("NAMED", "POSITIONAL"):
        res.errors.append("Parametre biçimi NAMED veya POSITIONAL olmalıdır.")

    for ctype in ("HEADER", "BODY", "FOOTER", "BUTTONS", "CAROUSEL"):
        if len(_by_type(components, ctype)) > 1:
            res.errors.append(f"Şablonda en fazla bir {ctype} bileşeni olabilir.")
    unknown = {c.get("type") for c in components} - {"HEADER", "BODY", "FOOTER", "BUTTONS", "CAROUSEL"}
    if unknown:
        res.errors.append(f"Bilinmeyen bileşen tipi: {', '.join(sorted(map(str, unknown)))}.")

    bodies = _by_type(components, "BODY")
    if not bodies:
        res.errors.append("Gövde (BODY) bileşeni zorunludur.")
    variables: list[str] = []

    header = next(iter(_by_type(components, "HEADER")), None)
    if header:
        hfmt = header.get("format", "TEXT")
        if hfmt == "TEXT":
            text = header.get("text", "")
            if not text or len(text) > MAX_HEADER_TEXT:
                res.errors.append(f"Metin başlığı 1-{MAX_HEADER_TEXT} karakter olmalıdır.")
            names = _check_variables(text, fmt, "Başlık", res) if text else []
            if len(names) > 1:
                res.errors.append("Metin başlığında en fazla bir değişken kullanılabilir.")
            _check_examples(header, names, fmt, "Başlık", res)
            variables += names
        elif hfmt in MEDIA_FORMATS:
            res.kind = hfmt if hfmt in ("IMAGE", "VIDEO") else "TEXT"
            _check_media_header(header, "Başlık", res, for_submission=for_submission)
        else:
            res.errors.append(f"Desteklenmeyen başlık biçimi '{hfmt}'.")

    if bodies:
        body = bodies[0]
        text = body.get("text", "")
        if not text.strip():
            res.errors.append("Gövde metni boş olamaz.")
        if len(text) > MAX_BODY:
            res.errors.append(f"Gövde metni en fazla {MAX_BODY} karakter olabilir (şu an {len(text)}).")
        names = _check_variables(text, fmt, "Gövde", res)
        _check_examples(body, names, fmt, "Gövde", res)
        variables += [n for n in names if n not in variables]

    footer = next(iter(_by_type(components, "FOOTER")), None)
    if footer:
        ftext = footer.get("text", "")
        if not ftext or len(ftext) > MAX_FOOTER:
            res.errors.append(f"Alt bilgi 1-{MAX_FOOTER} karakter olmalıdır.")
        if extract_variables(ftext):
            res.errors.append("Alt bilgide değişken kullanılamaz.")

    buttons_comp = next(iter(_by_type(components, "BUTTONS")), None)
    if buttons_comp:
        _check_buttons(buttons_comp.get("buttons", []), "Butonlar", res)

    carousel = next(iter(_by_type(components, "CAROUSEL")), None)
    if carousel:
        res.kind = "CAROUSEL"
        _validate_carousel(carousel, components, category, fmt, res, for_submission=for_submission)

    if category == "MARKETING" and not footer and not carousel:
        res.warnings.append("Pazarlama şablonlarına 'DURDUR yazarak çıkabilirsiniz' gibi bir alt bilgi önerilir.")

    res.variables = variables
    return res


def _card_shape(card: dict[str, Any]) -> tuple:
    comps = card.get("components", [])
    header = next((c.get("format") for c in comps if c.get("type") == "HEADER"), None)
    has_body = any(c.get("type") == "BODY" for c in comps)
    buttons = tuple(b.get("type") for c in comps if c.get("type") == "BUTTONS" for b in c.get("buttons", []))
    return (header, has_body, buttons)


def _validate_carousel(
    carousel: dict[str, Any],
    components: list[dict[str, Any]],
    category: str | None,
    fmt: str,
    res: TemplateCheck,
    *,
    for_submission: bool,
) -> None:
    if category != "MARKETING":
        res.errors.append("Carousel şablonları yalnızca MARKETING kategorisinde olabilir.")
    if _by_type(components, "HEADER") or _by_type(components, "BUTTONS") or _by_type(components, "FOOTER"):
        res.errors.append("Carousel şablonunda üst seviyede yalnızca BODY ve CAROUSEL bulunabilir.")
    cards = carousel.get("cards", [])
    if not CAROUSEL_MIN_CARDS <= len(cards) <= CAROUSEL_MAX_CARDS:
        res.errors.append(f"Carousel {CAROUSEL_MIN_CARDS}-{CAROUSEL_MAX_CARDS} kart içermelidir (şu an {len(cards)}).")
    for i, card in enumerate(cards, start=1):
        where = f"Kart {i}"
        comps = card.get("components", [])
        header = next((c for c in comps if c.get("type") == "HEADER"), None)
        if header is None or header.get("format") not in ("IMAGE", "VIDEO"):
            res.errors.append(f"{where}: IMAGE veya VIDEO başlığı zorunludur.")
        elif header:
            _check_media_header(header, where, res, for_submission=for_submission)
        body = next((c for c in comps if c.get("type") == "BODY"), None)
        if body:
            text = body.get("text", "")
            if len(text) > CAROUSEL_MAX_CARD_BODY:
                res.errors.append(f"{where}: kart metni en fazla {CAROUSEL_MAX_CARD_BODY} karakter olabilir.")
            names = _check_variables(text, fmt, where, res)
            _check_examples(body, names, fmt, where, res)
        btns = [b for c in comps if c.get("type") == "BUTTONS" for b in c.get("buttons", [])]
        if len(btns) > CAROUSEL_MAX_CARD_BUTTONS:
            res.errors.append(f"{where}: en fazla {CAROUSEL_MAX_CARD_BUTTONS} buton eklenebilir.")
        if not btns:
            res.errors.append(f"{where}: en az bir buton gereklidir.")
        _check_buttons(btns, where, res)
    if len({_card_shape(c) for c in cards}) > 1:
        res.errors.append(
            "Tüm kartların bileşen yapısı özdeş olmalıdır (aynı başlık türü, gövde varlığı ve buton tipleri)."
        )
