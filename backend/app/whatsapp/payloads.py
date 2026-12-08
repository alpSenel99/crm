"""Meta WhatsApp Cloud API v23.0 mesaj payload üreticileri.

Tüm fonksiyonlar saf (I/O yapmaz) ve `/{PHONE_NUMBER_ID}/messages` uç noktasına gönderilecek
JSON gövdesini döndürür. WhatsApp sınırları burada doğrulanır; ihlalde PayloadValidationError.
"""

from __future__ import annotations

import re
from typing import Any, Literal

from app.whatsapp.errors import PayloadValidationError

VAR_RE = re.compile(r"\{\{\s*([A-Za-z0-9_]+)\s*\}\}")

# Interactive mesaj sınırları
MAX_TEXT_BODY = 4096
MAX_INTERACTIVE_BODY = 1024
MAX_HEADER_TEXT = 60
MAX_FOOTER = 60
MAX_REPLY_BUTTONS = 3
MAX_BUTTON_TITLE = 20
MAX_LIST_ROWS = 10
MAX_LIST_SECTIONS = 10
MAX_ROW_TITLE = 24
MAX_ROW_DESCRIPTION = 72
MAX_SECTION_TITLE = 24
MAX_CAPTION = 1024

MediaType = Literal["image", "video", "document", "audio"]


def _base(to: str) -> dict[str, Any]:
    return {"messaging_product": "whatsapp", "recipient_type": "individual", "to": to}


def _check(errors: list[str]) -> None:
    if errors:
        raise PayloadValidationError(errors)


def extract_variables(text: str | None) -> list[str]:
    """Metindeki {{degisken}} adlarını ilk görülme sırasıyla döndürür."""
    seen: list[str] = []
    for name in VAR_RE.findall(text or ""):
        if name not in seen:
            seen.append(name)
    return seen


def render_text(text: str | None, values: dict[str, Any]) -> str:
    return VAR_RE.sub(lambda m: str(values.get(m.group(1), m.group(0))), text or "")


# ------------------------------------------------------------------ serbest mesajlar
def build_text(to: str, body: str, *, preview_url: bool = False, reply_to: str | None = None) -> dict[str, Any]:
    errors = []
    if not body or not body.strip():
        errors.append("Mesaj metni boş olamaz.")
    if len(body) > MAX_TEXT_BODY:
        errors.append(f"Mesaj metni en fazla {MAX_TEXT_BODY} karakter olabilir.")
    _check(errors)
    payload = _base(to) | {"type": "text", "text": {"preview_url": preview_url, "body": body}}
    if reply_to:
        payload["context"] = {"message_id": reply_to}
    return payload


def build_media(
    to: str,
    media_type: MediaType,
    *,
    media_id: str | None = None,
    link: str | None = None,
    caption: str | None = None,
    filename: str | None = None,
) -> dict[str, Any]:
    errors = []
    if bool(media_id) == bool(link):
        errors.append("Medya için media_id veya link alanlarından tam olarak biri verilmelidir.")
    if caption and media_type == "audio":
        errors.append("Ses mesajlarında açıklama (caption) desteklenmez.")
    if caption and len(caption) > MAX_CAPTION:
        errors.append(f"Açıklama en fazla {MAX_CAPTION} karakter olabilir.")
    _check(errors)
    obj: dict[str, Any] = {"id": media_id} if media_id else {"link": link}
    if caption:
        obj["caption"] = caption
    if filename and media_type == "document":
        obj["filename"] = filename
    return _base(to) | {"type": media_type, media_type: obj}


def _interactive_common(body: str, header_text: str | None, footer: str | None, errors: list[str]) -> dict[str, Any]:
    if not body or not body.strip():
        errors.append("Gövde metni boş olamaz.")
    elif len(body) > MAX_INTERACTIVE_BODY:
        errors.append(f"Gövde metni en fazla {MAX_INTERACTIVE_BODY} karakter olabilir.")
    if header_text and len(header_text) > MAX_HEADER_TEXT:
        errors.append(f"Başlık en fazla {MAX_HEADER_TEXT} karakter olabilir.")
    if footer and len(footer) > MAX_FOOTER:
        errors.append(f"Alt bilgi en fazla {MAX_FOOTER} karakter olabilir.")
    out: dict[str, Any] = {"body": {"text": body}}
    if header_text:
        out["header"] = {"type": "text", "text": header_text}
    if footer:
        out["footer"] = {"text": footer}
    return out


def build_reply_buttons(
    to: str,
    body: str,
    buttons: list[dict[str, str]],
    *,
    header_text: str | None = None,
    footer: str | None = None,
) -> dict[str, Any]:
    """buttons: [{"id": "uye_evet", "title": "Evet"}] — en fazla 3."""
    errors: list[str] = []
    common = _interactive_common(body, header_text, footer, errors)
    if not 1 <= len(buttons) <= MAX_REPLY_BUTTONS:
        errors.append(f"Buton sayısı 1 ile {MAX_REPLY_BUTTONS} arasında olmalıdır.")
    ids = [b.get("id", "") for b in buttons]
    if len(set(ids)) != len(ids):
        errors.append("Buton kimlikleri (id) benzersiz olmalıdır.")
    for b in buttons:
        if not b.get("id"):
            errors.append("Her butonun bir kimliği (id) olmalıdır.")
        title = b.get("title", "")
        if not title or len(title) > MAX_BUTTON_TITLE:
            errors.append(f"Buton başlığı 1-{MAX_BUTTON_TITLE} karakter olmalıdır: '{title}'.")
    _check(errors)
    interactive = {
        "type": "button",
        **common,
        "action": {"buttons": [{"type": "reply", "reply": {"id": b["id"], "title": b["title"]}} for b in buttons]},
    }
    return _base(to) | {"type": "interactive", "interactive": interactive}


def build_list(
    to: str,
    body: str,
    button_label: str,
    sections: list[dict[str, Any]],
    *,
    header_text: str | None = None,
    footer: str | None = None,
) -> dict[str, Any]:
    """sections: [{"title": "...", "rows": [{"id": "...", "title": "...", "description": "..."}]}]"""
    errors: list[str] = []
    common = _interactive_common(body, header_text, footer, errors)
    if not button_label or len(button_label) > MAX_BUTTON_TITLE:
        errors.append(f"Liste buton etiketi 1-{MAX_BUTTON_TITLE} karakter olmalıdır.")
    if not 1 <= len(sections) <= MAX_LIST_SECTIONS:
        errors.append(f"Bölüm sayısı 1 ile {MAX_LIST_SECTIONS} arasında olmalıdır.")
    rows = [r for s in sections for r in s.get("rows", [])]
    if not 1 <= len(rows) <= MAX_LIST_ROWS:
        errors.append(f"Toplam satır sayısı 1 ile {MAX_LIST_ROWS} arasında olmalıdır (şu an {len(rows)}).")
    if len(sections) > 1 and any(not s.get("title") for s in sections):
        errors.append("Birden fazla bölüm varsa her bölümün başlığı olmalıdır.")
    for s in sections:
        if s.get("title") and len(s["title"]) > MAX_SECTION_TITLE:
            errors.append(f"Bölüm başlığı en fazla {MAX_SECTION_TITLE} karakter olabilir.")
    ids = [r.get("id") for r in rows]
    if len(set(ids)) != len(ids):
        errors.append("Satır kimlikleri benzersiz olmalıdır.")
    for r in rows:
        if not r.get("id"):
            errors.append("Her satırın bir kimliği (id) olmalıdır.")
        if not r.get("title") or len(r["title"]) > MAX_ROW_TITLE:
            errors.append(f"Satır başlığı 1-{MAX_ROW_TITLE} karakter olmalıdır: '{r.get('title', '')}'.")
        if r.get("description") and len(r["description"]) > MAX_ROW_DESCRIPTION:
            errors.append(f"Satır açıklaması en fazla {MAX_ROW_DESCRIPTION} karakter olabilir.")
    _check(errors)

    def _row(r: dict[str, Any]) -> dict[str, Any]:
        out = {"id": r["id"], "title": r["title"]}
        if r.get("description"):
            out["description"] = r["description"]
        return out

    clean_sections = []
    for s in sections:
        sec: dict[str, Any] = {"rows": [_row(r) for r in s["rows"]]}
        if s.get("title"):
            sec["title"] = s["title"]
        clean_sections.append(sec)
    interactive = {"type": "list", **common, "action": {"button": button_label, "sections": clean_sections}}
    return _base(to) | {"type": "interactive", "interactive": interactive}


# ------------------------------------------------------------------ şablon mesajları
def _text_params(text: str, values: dict[str, Any], parameter_format: str, where: str, errors: list[str]) -> list:
    names = extract_variables(text)
    params = []
    if parameter_format == "POSITIONAL":
        names = sorted(names, key=lambda n: int(n) if n.isdigit() else 0)
    for name in names:
        if name not in values or values[name] is None or str(values[name]).strip() == "":
            errors.append(f"{where}: '{name}' değişkeni için değer verilmedi.")
            continue
        p: dict[str, Any] = {"type": "text", "text": str(values[name])}
        if parameter_format == "NAMED":
            p["parameter_name"] = name
        params.append(p)
    return params


def _media_param(fmt: str, media: dict[str, Any] | None, where: str, errors: list[str]) -> dict[str, Any] | None:
    kind = fmt.lower()
    if not media or not (media.get("id") or media.get("link")):
        errors.append(f"{where}: {fmt} başlığı için medya (media_id) gerekli.")
        return None
    obj = {"id": media["id"]} if media.get("id") else {"link": media["link"]}
    return {"type": kind, kind: obj}


def _button_components(
    buttons: list[dict[str, Any]],
    button_params: dict[int, str] | None,
    where: str,
    errors: list[str],
) -> list[dict[str, Any]]:
    button_params = button_params or {}
    out = []
    for index, btn in enumerate(buttons):
        btype = btn.get("type")
        if btype == "QUICK_REPLY":
            # Payload verilmezse buton metni kullanılır: webhook'ta yanıt öngörülebilir olur
            payload = button_params.get(index, btn.get("text", ""))
            out.append(
                {
                    "type": "button",
                    "sub_type": "quick_reply",
                    "index": str(index),
                    "parameters": [{"type": "payload", "payload": payload}],
                }
            )
        elif btype == "URL" and extract_variables(btn.get("url")):
            if index not in button_params:
                errors.append(f"{where}: {index}. URL butonunun dinamik kısmı için değer verilmedi.")
                continue
            out.append(
                {
                    "type": "button",
                    "sub_type": "url",
                    "index": str(index),
                    "parameters": [{"type": "text", "text": str(button_params[index])}],
                }
            )
    return out


def build_template(
    to: str,
    template: dict[str, Any],
    *,
    values: dict[str, Any] | None = None,
    header_media: dict[str, Any] | None = None,
    button_params: dict[int, str] | None = None,
    cards: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Saklanan şablon tanımından gönderim payload'ı üretir.

    template: {"name", "language", "parameter_format", "components"} (Meta oluşturma formatı)
    values: {"uye_adi": "Ayşe", ...} — gövde/başlık değişkenleri
    header_media: {"id": "<media_id>"} — IMAGE/VIDEO/DOCUMENT başlıklı şablonlar için
    button_params: {buton_index: payload veya URL soneki}
    cards: carousel için kart başına {"media": {"id": ...}, "values": {...}, "button_params": {...}}
    """
    values = values or {}
    fmt = template.get("parameter_format", "NAMED")
    errors: list[str] = []
    components: list[dict[str, Any]] = []

    for comp in template.get("components", []):
        ctype = comp.get("type")
        if ctype == "HEADER":
            hfmt = comp.get("format", "TEXT")
            if hfmt == "TEXT":
                params = _text_params(comp.get("text", ""), values, fmt, "Başlık", errors)
                if params:
                    components.append({"type": "header", "parameters": params})
            elif hfmt in ("IMAGE", "VIDEO", "DOCUMENT"):
                p = _media_param(hfmt, header_media, "Başlık", errors)
                if p:
                    components.append({"type": "header", "parameters": [p]})
        elif ctype == "BODY":
            params = _text_params(comp.get("text", ""), values, fmt, "Gövde", errors)
            if params:
                components.append({"type": "body", "parameters": params})
        elif ctype == "BUTTONS":
            components.extend(_button_components(comp.get("buttons", []), button_params, "Butonlar", errors))
        elif ctype == "CAROUSEL":
            components.append(_carousel_component(comp, cards or [], fmt, errors))

    _check(errors)
    return _base(to) | {
        "type": "template",
        "template": {
            "name": template["name"],
            "language": {"code": template.get("language", "tr")},
            "components": components,
        },
    }


def _carousel_component(
    comp: dict[str, Any], cards: list[dict[str, Any]], fmt: str, errors: list[str]
) -> dict[str, Any]:
    defined = comp.get("cards", [])
    if len(cards) != len(defined):
        errors.append(f"Carousel: şablonda {len(defined)} kart var, {len(cards)} kart verisi verildi.")
    out_cards = []
    for card_index, card_def in enumerate(defined):
        data = cards[card_index] if card_index < len(cards) else {}
        where = f"Kart {card_index + 1}"
        card_components: list[dict[str, Any]] = []
        for cc in card_def.get("components", []):
            ctype = cc.get("type")
            if ctype == "HEADER":
                p = _media_param(cc.get("format", "IMAGE"), data.get("media"), where, errors)
                if p:
                    card_components.append({"type": "header", "parameters": [p]})
            elif ctype == "BODY":
                params = _text_params(cc.get("text", ""), data.get("values", {}), fmt, where, errors)
                if params:
                    card_components.append({"type": "body", "parameters": params})
            elif ctype == "BUTTONS":
                card_components.extend(
                    _button_components(cc.get("buttons", []), data.get("button_params"), where, errors)
                )
        out_cards.append({"card_index": card_index, "components": card_components})
    return {"type": "carousel", "cards": out_cards}


def render_template_preview(template: dict[str, Any], values: dict[str, Any]) -> dict[str, Any]:
    """Gelen kutusu / simülatör için okunabilir özet (gönderilen içeriğin insan dostu hali)."""
    out: dict[str, Any] = {"name": template["name"]}
    for comp in template.get("components", []):
        ctype = comp.get("type")
        if ctype == "HEADER":
            out["header"] = (
                render_text(comp.get("text"), values) if comp.get("format", "TEXT") == "TEXT" else comp.get("format")
            )
        elif ctype == "BODY":
            out["body"] = render_text(comp.get("text"), values)
        elif ctype == "FOOTER":
            out["footer"] = comp.get("text")
        elif ctype == "BUTTONS":
            out["buttons"] = [b.get("text") for b in comp.get("buttons", [])]
        elif ctype == "CAROUSEL":
            out["cards"] = [
                {
                    "body": next((c.get("text") for c in card["components"] if c["type"] == "BODY"), None),
                    "header": next((c.get("format") for c in card["components"] if c["type"] == "HEADER"), None),
                    "buttons": [
                        b.get("text")
                        for c in card["components"]
                        if c["type"] == "BUTTONS"
                        for b in c.get("buttons", [])
                    ],
                }
                for card in comp.get("cards", [])
            ]
    return out
