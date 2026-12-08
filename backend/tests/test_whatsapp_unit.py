"""Faz 2 saf birim testleri: payload üreticileri, şablon kuralları, imza, medya, içe aktarma yardımcıları."""

from __future__ import annotations

import io
from datetime import date

import pytest
from PIL import Image

from app.services.media import MediaValidationError, inspect_media, sniff_mime
from app.services.member_io import RegionIndex, _canonical_header, parse_bool, parse_date, parse_list, read_table
from app.services.template_vars import VariableResolutionError, resolve_variables
from app.whatsapp import payloads as p
from app.whatsapp.errors import PayloadValidationError
from app.whatsapp.signature import sign, verify_signature
from app.whatsapp.template_rules import validate_template

TO = "905551112233"


# ------------------------------------------------------------------ payload üreticileri
def test_build_text():
    out = p.build_text(TO, "Merhaba", reply_to="wamid.X")
    assert out == {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": TO,
        "type": "text",
        "text": {"preview_url": False, "body": "Merhaba"},
        "context": {"message_id": "wamid.X"},
    }
    with pytest.raises(PayloadValidationError):
        p.build_text(TO, "   ")
    with pytest.raises(PayloadValidationError):
        p.build_text(TO, "a" * 4097)


def test_build_media_requires_exactly_one_source():
    out = p.build_media(TO, "image", media_id="123", caption="Afiş")
    assert out["image"] == {"id": "123", "caption": "Afiş"}
    with pytest.raises(PayloadValidationError):
        p.build_media(TO, "image")
    with pytest.raises(PayloadValidationError):
        p.build_media(TO, "image", media_id="1", link="https://x")


def test_reply_buttons_limits():
    btns = [{"id": f"b{i}", "title": f"Seçenek {i}"} for i in range(3)]
    out = p.build_reply_buttons(TO, "Seçin", btns)
    assert out["interactive"]["type"] == "button"
    assert len(out["interactive"]["action"]["buttons"]) == 3
    with pytest.raises(PayloadValidationError):
        p.build_reply_buttons(TO, "Seçin", [*btns, {"id": "b4", "title": "Dört"}])
    with pytest.raises(PayloadValidationError) as e:
        p.build_reply_buttons(TO, "Seçin", [{"id": "x", "title": "Y" * 21}])
    assert "20" in str(e.value.errors)


def test_list_limits():
    rows = [{"id": f"r{i}", "title": f"Satır {i}"} for i in range(10)]
    out = p.build_list(TO, "Konu seçin", "Konular", [{"title": "Başlıklar", "rows": rows}])
    assert out["interactive"]["action"]["button"] == "Konular"
    with pytest.raises(PayloadValidationError):
        p.build_list(TO, "Konu", "Konular", [{"rows": [*rows, {"id": "r10", "title": "fazla"}]}])
    with pytest.raises(PayloadValidationError):
        p.build_list(TO, "Konu", "Konular", [{"rows": [{"id": "a", "title": "T" * 25}]}])


NAMED_TEMPLATE = {
    "name": "etkinlik_daveti",
    "language": "tr",
    "category": "MARKETING",
    "parameter_format": "NAMED",
    "components": [
        {"type": "HEADER", "format": "IMAGE", "example": {"header_handle": ["h"]}},
        {
            "type": "BODY",
            "text": "Sayın {{uye_adi}}, {{etkinlik_yeri}} etkinliğimize davetlisiniz.",
            "example": {
                "body_text_named_params": [
                    {"param_name": "uye_adi", "example": "Ayşe"},
                    {"param_name": "etkinlik_yeri", "example": "Kadıköy"},
                ]
            },
        },
        {"type": "FOOTER", "text": "Durdurmak için DURDUR yazın."},
        {
            "type": "BUTTONS",
            "buttons": [
                {"type": "QUICK_REPLY", "text": "Katılacağım"},
                {"type": "URL", "text": "Detaylar", "url": "https://ornek.org/e/{{1}}", "example": ["abc"]},
            ],
        },
    ],
}


def test_build_template_named_params_image_header_and_buttons():
    out = p.build_template(
        TO,
        NAMED_TEMPLATE,
        values={"uye_adi": "Ayşe", "etkinlik_yeri": "Kadıköy"},
        header_media={"id": "MEDIA1"},
        button_params={1: "etk-42"},
    )
    t = out["template"]
    assert t["name"] == "etkinlik_daveti" and t["language"] == {"code": "tr"}
    comps = {(c["type"], c.get("index")): c for c in t["components"]}
    assert comps[("header", None)]["parameters"] == [{"type": "image", "image": {"id": "MEDIA1"}}]
    assert comps[("body", None)]["parameters"] == [
        {"type": "text", "parameter_name": "uye_adi", "text": "Ayşe"},
        {"type": "text", "parameter_name": "etkinlik_yeri", "text": "Kadıköy"},
    ]
    qr = next(c for c in t["components"] if c.get("sub_type") == "quick_reply")
    url = next(c for c in t["components"] if c.get("sub_type") == "url")
    assert qr["parameters"][0]["type"] == "payload"
    assert url["parameters"] == [{"type": "text", "text": "etk-42"}]


def test_build_template_missing_values_raise():
    with pytest.raises(PayloadValidationError) as e:
        p.build_template(TO, NAMED_TEMPLATE, values={"uye_adi": "Ayşe"}, header_media={"id": "M"})
    joined = " ".join(e.value.errors)
    assert "etkinlik_yeri" in joined and "URL" in joined or "1" in joined


CAROUSEL = {
    "name": "kampanya_carousel",
    "language": "tr",
    "category": "MARKETING",
    "parameter_format": "NAMED",
    "components": [
        {
            "type": "BODY",
            "text": "Merhaba {{uye_adi}}, haftanın etkinlikleri:",
            "example": {"body_text_named_params": [{"param_name": "uye_adi", "example": "Ayşe"}]},
        },
        {
            "type": "CAROUSEL",
            "cards": [
                {
                    "components": [
                        {"type": "HEADER", "format": "IMAGE", "example": {"header_handle": ["h"]}},
                        {"type": "BODY", "text": f"Etkinlik {i} için kayıt açık."},
                        {"type": "BUTTONS", "buttons": [{"type": "QUICK_REPLY", "text": "Katılıyorum"}]},
                    ]
                }
                for i in (1, 2)
            ],
        },
    ],
}


def test_build_carousel_uses_card_index():
    out = p.build_template(
        TO, CAROUSEL, values={"uye_adi": "Ali"}, cards=[{"media": {"id": "A"}}, {"media": {"id": "B"}}]
    )
    carousel = next(c for c in out["template"]["components"] if c["type"] == "carousel")
    assert [c["card_index"] for c in carousel["cards"]] == [0, 1]
    assert carousel["cards"][1]["components"][0]["parameters"][0]["image"] == {"id": "B"}
    with pytest.raises(PayloadValidationError):
        p.build_template(TO, CAROUSEL, values={"uye_adi": "Ali"}, cards=[{"media": {"id": "A"}}])


# ------------------------------------------------------------------ şablon kuralları
def test_validator_accepts_valid_templates():
    assert validate_template(NAMED_TEMPLATE, for_submission=True).ok
    check = validate_template(CAROUSEL, for_submission=True)
    assert check.ok, check.errors
    assert check.kind == "CAROUSEL"


def _with(tpl, **changes):
    import copy

    t = copy.deepcopy(tpl)
    for k, v in changes.items():
        t[k] = v
    return t


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda t: t.update(name="Etkinlik Daveti"), "ad"),
        (lambda t: t["components"][1].update(text="{{uye_adi}} merhaba {{etkinlik_yeri}}"), "başlayamaz"),
        (lambda t: t["components"][1].update(text="Merhaba {{uye_adi}}, yer: {{etkinlik_yeri}}"), "bitemez"),
        (lambda t: t["components"][1].update(example={}), "örnek"),
        (lambda t: t["components"][2].update(text="Alt {{x}}"), "Alt bilgi"),
        (lambda t: t["components"][3]["buttons"][0].update(text="Bilgilendirme Almak İstiyorum"), "25"),
        (lambda t: t["components"][3]["buttons"][1].update(url="https://ornek.org/{{1}}/x"), "sonda"),
        (lambda t: t["components"].pop(1), "BODY"),
        (lambda t: t.update(category="AUTHENTICATION"), "AUTHENTICATION"),
    ],
)
def test_validator_rejects(mutate, needle):
    import copy

    t = copy.deepcopy(NAMED_TEMPLATE)
    mutate(t)
    check = validate_template(t, for_submission=True)
    assert not check.ok
    assert any(needle.lower() in e.lower() for e in check.errors), check.errors


def test_validator_media_header_handle_only_required_on_submission():
    import copy

    t = copy.deepcopy(NAMED_TEMPLATE)
    t["components"][0]["example"] = {}
    assert validate_template(t).ok
    assert validate_template(t).warnings
    assert not validate_template(t, for_submission=True).ok


def test_validator_carousel_rules():
    import copy

    one_card = copy.deepcopy(CAROUSEL)
    one_card["components"][1]["cards"] = one_card["components"][1]["cards"][:1]
    assert not validate_template(one_card).ok

    utility = copy.deepcopy(CAROUSEL)
    utility["category"] = "UTILITY"
    assert not validate_template(utility).ok

    mismatched = copy.deepcopy(CAROUSEL)
    mismatched["components"][1]["cards"][1]["components"][2]["buttons"].append({"type": "QUICK_REPLY", "text": "Sonra"})
    assert not validate_template(mismatched).ok


def test_seed_templates_are_valid():
    import json
    from pathlib import Path

    data = json.loads((Path(__file__).parents[1] / "app/seed/data/templates.json").read_text(encoding="utf-8"))
    for tpl in data:
        check = validate_template(tpl)
        assert check.ok, (tpl["name"], check.errors)


# ------------------------------------------------------------------ imza
def test_signature_roundtrip():
    body = b'{"a":1}'
    header = sign(body, "s3cret")
    assert header.startswith("sha256=")
    assert verify_signature(body, header, "s3cret")
    assert not verify_signature(body + b" ", header, "s3cret")
    assert not verify_signature(body, header, "other")
    assert not verify_signature(body, None, "s3cret")
    assert not verify_signature(body, "sha1=abc", "s3cret")
    assert not verify_signature(body, header, None)


# ------------------------------------------------------------------ medya
def _png(w: int, h: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "red").save(buf, "PNG")
    return buf.getvalue()


def test_media_sniff_and_limits():
    assert sniff_mime(_png(10, 10)) == "image/png"
    assert sniff_mime(b"\xff\xd8\xff\xe0rest") == "image/jpeg"
    assert sniff_mime(b"\x00\x00\x00\x18ftypmp42") == "video/mp4"
    assert sniff_mime(b"GIF89a") is None

    ok = inspect_media(_png(1080, 1080))
    assert ok.kind == "image" and (ok.width, ok.height) == (1080, 1080) and not ok.warnings
    assert inspect_media(_png(800, 300)).warnings  # önerilen oran dışı

    with pytest.raises(MediaValidationError):
        inspect_media(b"GIF89a....")
    with pytest.raises(MediaValidationError):
        inspect_media(b"\xff\xd8\xff" + b"0" * (5 * 1024 * 1024 + 1))
    with pytest.raises(MediaValidationError):
        inspect_media(b"\x00\x00\x00\x18ftypmp42" + b"0" * (16 * 1024 * 1024 + 1))


# ------------------------------------------------------------------ değişken çözümleme
class _FakeMember:
    full_name = "Ayşe Yılmaz"
    membership_no = "TR-1"
    role_title = None
    district = type("D", (), {"name": "Kadıköy"})()
    province = type("P", (), {"name": "İstanbul"})()


def test_resolve_variables():
    mapping = {"uye_adi": "member.first_name", "ilce": "member.district.name", "yer": "static"}
    out = resolve_variables(mapping, ["uye_adi", "ilce", "yer"], _FakeMember(), {"yer": "Moda Sahnesi"})
    assert out == {"uye_adi": "Ayşe", "ilce": "Kadıköy", "yer": "Moda Sahnesi"}
    with pytest.raises(VariableResolutionError):
        resolve_variables({"g": "member.role_title"}, ["g"], _FakeMember(), {})


# ------------------------------------------------------------------ içe aktarma yardımcıları
def test_import_parsers():
    assert _canonical_header("Ad Soyad") == "full_name"
    assert _canonical_header("TELEFON") == "phone"
    assert _canonical_header("İlçe") == "district"
    assert _canonical_header("Açık Rıza") == "opt_in"
    assert _canonical_header("bilinmeyen") is None
    assert parse_bool("EVET") is True and parse_bool("Hayır") is False and parse_bool("") is False
    assert parse_bool("VAR") is True
    with pytest.raises(ValueError):
        parse_bool("belki")
    assert parse_date("15.03.2024") == date(2024, 3, 15)
    assert parse_date("2024-03-15") == date(2024, 3, 15)
    with pytest.raises(ValueError):
        parse_date("15 Mart")
    assert parse_list("gençlik; eğitim, gençlik|çevre") == ["gençlik", "eğitim", "çevre"]


def test_read_table_csv_semicolon_and_cp1254():
    text = "Ad Soyad;Telefon;İl\nAyşe Çelik;05551112233;İstanbul\n"
    headers, rows = read_table(text.encode("cp1254"))
    assert headers == ["full_name", "phone", "province"]
    assert list(rows) == [["Ayşe Çelik", "05551112233", "İstanbul"]]


class _R:
    def __init__(self, id, name, province_id=None):
        self.id, self.name, self.province_id = id, name, province_id


def test_region_index():
    idx = RegionIndex(
        [_R(34, "İstanbul"), _R(6, "Ankara")],
        [_R(1, "Kadıköy", 34), _R(2, "Çankaya", 6), _R(3, "Merkez", 34), _R(4, "Merkez", 6)],
    )
    assert idx.resolve("istanbul", "KADIKÖY") == (34, 1)
    assert idx.resolve("34", "") == (34, None)
    assert idx.resolve("06", "") == (6, None)
    assert idx.resolve("", "Çankaya") == (6, 2)
    with pytest.raises(ValueError, match="birden fazla"):
        idx.resolve("", "Merkez")
    with pytest.raises(ValueError, match="ait değil"):
        idx.resolve("Ankara", "Kadıköy")
