"""Veritabanı gerektirmeyen birim testleri."""

from __future__ import annotations

import json
import uuid
from importlib import resources

import jwt
import pyotp
import pytest

from app.core import totp
from app.core.logging import mask_phone
from app.core.security import (
    create_access_token,
    decode_access_token,
    hash_password,
    validate_password_strength,
    verify_password,
)
from app.models.enums import UserRole
from app.rbac.roles import MANAGEABLE_ROLES, ROLE_PERMISSIONS, Perm, has_permission
from app.services.audit import sanitize
from app.utils.phone import normalize_phone
from app.utils.turkish import search_key, slugify, tr_lower, tr_title, tr_upper


# ------------------------------------------------------------------ telefon
@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("+90 555 111 22 33", "905551112233"),
        ("+90 (555) 111-22-33", "905551112233"),
        ("0555-111-22-33", "905551112233"),
        ("0555 111 2233", "905551112233"),
        ("5551112233", "905551112233"),
        ("905551112233", "905551112233"),
        ("0090 555 111 2233", "905551112233"),
        ("905551112233.0", "905551112233"),  # Excel'den gelen float
        (905551112233, "905551112233"),
        ("0212 444 00 00", "902124440000"),  # sabit hat
        ("+49 151 23456789", "4915123456789"),  # yurt dışı
        ("12345", None),
        ("", None),
        ("   ", None),
        (None, None),
        ("telefon yok", None),
    ],
)
def test_normalize_phone(raw, expected):
    assert normalize_phone(raw) == expected


# ------------------------------------------------------------------ Türkçe
def test_tr_lower_upper():
    assert tr_lower("IŞIK") == "ışık"
    assert tr_lower("İSTANBUL") == "istanbul"
    assert tr_lower("ÇAĞLAYAN ÖZGÜR") == "çağlayan özgür"
    assert tr_upper("istanbul") == "İSTANBUL"
    assert tr_upper("ışık") == "IŞIK"
    assert tr_upper("şükrü güneş") == "ŞÜKRÜ GÜNEŞ"
    # Python'un varsayılanı yanlış sonuç verir — neden özel fonksiyon gerektiğinin kanıtı
    assert "İ".lower() != "i"


def test_tr_title_and_search_key():
    assert tr_title("iPEK  ışık") == "İpek Işık"
    assert search_key("  IŞIK   Öztürk ") == "ışık öztürk"
    assert search_key("Işık") == search_key("IŞIK") == search_key("ışık")


def test_slugify():
    assert slugify("Şanlıurfa") == "sanliurfa"
    assert slugify("İstanbul") == "istanbul"
    assert slugify("Iğdır") == "igdir"


def test_turkish_roundtrip_json():
    text = "İı Şş Ğğ Üü Öö Çç"
    assert json.loads(json.dumps({"t": text}, ensure_ascii=False))["t"] == text


# ------------------------------------------------------------------ seed verisi
def test_seed_regions_file():
    data = json.loads(resources.files("app.seed").joinpath("data", "iller_ilceler.json").read_text("utf-8"))
    assert len(data) == 81
    assert sorted(p["id"] for p in data) == list(range(1, 82))
    assert sum(len(p["districts"]) for p in data) == 973
    by_name = {p["name"]: p for p in data}
    assert by_name["İstanbul"]["id"] == 34 and len(by_name["İstanbul"]["districts"]) == 39
    assert "Kadıköy" in by_name["İstanbul"]["districts"]
    for p in data:
        assert len(p["districts"]) == len(set(p["districts"])), p["name"]


def test_seed_templates_file():
    data = json.loads(resources.files("app.seed").joinpath("data", "templates.json").read_text("utf-8"))
    names = {t["name"] for t in data}
    assert names == {
        "yeni_uye_karsilama",
        "ilce_toplanti_daveti",
        "gonullu_gorev_cagrisi",
        "etkinlik_hatirlatma",
        "anket_gorus_bildirimi",
        "uyelik_bilgi_guncelleme",
        "toplanti_sonrasi_tesekkur",
        "iletisim_tercihi_cikis",
        "ilce_etkinlikleri_carousel",
        "sikayet_durumu",
    }
    davet = next(t for t in data if t["name"] == "ilce_toplanti_daveti")
    buttons = next(c for c in davet["components"] if c["type"] == "BUTTONS")["buttons"]
    assert [b["text"] for b in buttons] == ["Katılacağım", "Katılamayacağım", "Detaylı Bilgi"]

    carousel = next(t for t in data if t["name"] == "ilce_etkinlikleri_carousel")
    assert carousel["category"] == "MARKETING"
    cards = next(c for c in carousel["components"] if c["type"] == "CAROUSEL")["cards"]
    assert len(cards) == 3
    shapes = {tuple((c["type"], c.get("format")) for c in card["components"]) for card in cards}
    assert len(shapes) == 1, "Tüm kartların bileşen yapısı özdeş olmalı"


def test_seed_flows_file():
    data = json.loads(resources.files("app.seed").joinpath("data", "flows.json").read_text("utf-8"))
    assert {f["key"] for f in data} == {
        "global_opt_out",
        "global_opt_in",
        "etkinlik_katilim_yaniti",
        "yeni_uye_gonullu_yonlendirme",
    }
    for f in data:
        ids = {n["id"] for n in f["graph"]["nodes"]}
        for e in f["graph"]["edges"]:
            assert e["source"] in ids and e["target"] in ids, (f["key"], e)
        for n in f["graph"]["nodes"]:
            if n["type"] == "SEND_INTERACTIVE_BUTTONS":
                assert len(n["data"]["buttons"]) <= 3


# ------------------------------------------------------------------ güvenlik
def test_password_hash_roundtrip():
    h = hash_password("GüçlüParola2026!")
    assert h.startswith("$argon2id$")
    assert verify_password("GüçlüParola2026!", h)
    assert not verify_password("yanlış", h)
    assert not verify_password("herhangi", None)


def test_password_strength():
    with pytest.raises(ValueError):
        validate_password_strength("kisa1")
    with pytest.raises(ValueError):
        validate_password_strength("sadeceharflerdenolusan")
    validate_password_strength("Uzun-Parola-2026")


def test_access_token_roundtrip_and_tamper():
    uid = uuid.uuid4()
    token, ttl = create_access_token(user_id=uid, role="DISTRICT_ADMIN", province_id=34, district_id=7)
    assert ttl == 15 * 60
    payload = decode_access_token(token)
    assert payload["sub"] == str(uid) and payload["prov"] == 34 and payload["dist"] == 7
    header, body, _sig = token.split(".")
    tampered_body = jwt.utils.base64url_encode(
        jwt.utils.base64url_decode(body).replace(b'"DISTRICT_ADMIN"', b'"SUPER_ADMIN"')
    ).decode()
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(f"{header}.{tampered_body}.{_sig}")
    forged = jwt.encode({"sub": str(uid), "type": "access", "iat": 0, "exp": 9999999999}, "baska-anahtar" * 4)
    with pytest.raises(jwt.InvalidSignatureError):
        decode_access_token(forged)


def test_totp_encrypted_secret():
    secret = totp.new_secret()
    enc = totp.encrypt_secret(secret)
    assert secret.encode() not in enc
    assert totp.verify_code(enc, pyotp.TOTP(secret).now())
    assert not totp.verify_code(enc, "000000") or pyotp.TOTP(secret).now() == "000000"
    assert not totp.verify_code(enc, "abc")


def test_mask_phone_and_sanitize():
    assert mask_phone("Mesaj 905551112233 numarasına gitti") == "Mesaj 90555***2233 numarasına gitti"
    clean = sanitize({"password": "x", "phone": "905551112233", "nested": {"token_hash": "y"}})
    assert clean == {"password": "***", "phone": "90555***2233", "nested": {"token_hash": "***"}}


# ------------------------------------------------------------------ RBAC matrisi
def test_permission_matrix():
    assert ROLE_PERMISSIONS[UserRole.SUPER_ADMIN] == frozenset(Perm)
    assert has_permission(UserRole.PROVINCE_ADMIN, Perm.KVKK_ERASE)
    assert not has_permission(UserRole.DISTRICT_ADMIN, Perm.KVKK_ERASE)
    assert not has_permission(UserRole.DISTRICT_ADMIN, Perm.AUDIT_READ)
    assert not has_permission(UserRole.PROVINCE_ADMIN, Perm.TEMPLATE_MANAGE)
    assert not has_permission(UserRole.PROVINCE_ADMIN, Perm.FLOW_MANAGE)
    vol = ROLE_PERMISSIONS[UserRole.VOLUNTEER]
    assert Perm.MEMBER_EXPORT not in vol and Perm.CAMPAIGN_SEND not in vol and Perm.USER_MANAGE not in vol
    assert MANAGEABLE_ROLES[UserRole.DISTRICT_ADMIN] == {UserRole.VOLUNTEER}
    assert UserRole.SUPER_ADMIN not in MANAGEABLE_ROLES[UserRole.PROVINCE_ADMIN]
