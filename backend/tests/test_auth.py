"""Kimlik doğrulama: giriş, kilitleme, refresh rotasyonu, TOTP, rol değişiminde token iptali."""

from __future__ import annotations

import pyotp
from sqlalchemy import select

from app.core.config import get_settings
from app.models import AuditLog
from app.models.enums import UserRole
from tests.conftest import TEST_PASSWORD, auth, get_district, login, make_user

COOKIE = get_settings().refresh_cookie_name


async def test_login_me_and_permissions(client, db):
    kadikoy = await get_district(db, "Kadıköy")
    user = await make_user(db, UserRole.DISTRICT_ADMIN, province_id=34, district_id=kadikoy.id)

    r = await client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok" and body["token_type"] == "bearer"
    assert COOKIE in r.cookies

    me = (await client.get("/api/v1/auth/me", headers=auth(body["access_token"]))).json()
    assert me["role"] == "DISTRICT_ADMIN"
    assert me["role_label"] == "İlçe Sorumlusu"
    assert me["district_name"] == "Kadıköy" and me["province_name"] == "İstanbul"
    assert "member:read" in me["permissions"] and "kvkk:erase" not in me["permissions"]


async def test_unauthenticated_and_bad_token(client):
    assert (await client.get("/api/v1/auth/me")).status_code == 401
    assert (await client.get("/api/v1/auth/me", headers=auth("bozuk.token.degeri"))).status_code == 401


async def test_wrong_password_lockout_and_audit(client, db):
    user = await make_user(db, UserRole.SUPER_ADMIN)
    for _ in range(get_settings().login_max_failed):
        r = await client.post("/api/v1/auth/login", json={"email": user.email, "password": "YanlisParola1"})
        assert r.status_code == 401
        assert r.json()["detail"] == "E-posta veya parola hatalı."

    # Doğru parola da artık kilit nedeniyle reddedilir
    r = await client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert r.status_code == 423

    failures = (
        (
            await db.execute(
                select(AuditLog).where(AuditLog.actor_user_id == user.id, AuditLog.action == "auth.login_failed")
            )
        )
        .scalars()
        .all()
    )
    assert len(failures) == get_settings().login_max_failed


async def test_unknown_email_same_error(client):
    r = await client.post("/api/v1/auth/login", json={"email": "yok@test.example", "password": "Herhangi123"})
    assert r.status_code == 401
    assert r.json()["detail"] == "E-posta veya parola hatalı."


async def test_refresh_rotation_and_reuse_detection(client, db):
    user = await make_user(db, UserRole.SUPER_ADMIN)
    r = await client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    first_cookie = r.cookies[COOKIE]

    client.cookies.clear()  # yanıtın jar'a yazdığı kopyayla çakışmasın
    client.cookies.set(COOKIE, first_cookie)
    r2 = await client.post("/api/v1/auth/refresh")
    assert r2.status_code == 200
    second_cookie = r2.cookies[COOKIE]
    assert second_cookie != first_cookie

    # Eski (döndürülmüş) token tekrar kullanılırsa → reddedilir ve tüm aile iptal edilir
    client.cookies.clear()
    client.cookies.set(COOKIE, first_cookie)
    r3 = await client.post("/api/v1/auth/refresh")
    assert r3.status_code == 401

    client.cookies.clear()
    client.cookies.set(COOKIE, second_cookie)
    r4 = await client.post("/api/v1/auth/refresh")
    assert r4.status_code == 401, "Yeniden kullanım tespitinden sonra yeni token da iptal olmalı"
    client.cookies.clear()


async def test_totp_setup_and_mfa_login(client, db):
    user = await make_user(db, UserRole.SUPER_ADMIN)
    token = await login(client, user.email)

    setup = (await client.post("/api/v1/auth/2fa/setup", headers=auth(token))).json()
    assert setup["otpauth_uri"].startswith("otpauth://totp/")
    secret = setup["secret"]

    bad = await client.post("/api/v1/auth/2fa/verify", headers=auth(token), json={"code": "000000"})
    if pyotp.TOTP(secret).now() != "000000":
        assert bad.status_code == 400
    ok = await client.post("/api/v1/auth/2fa/verify", headers=auth(token), json={"code": pyotp.TOTP(secret).now()})
    assert ok.status_code == 204

    # Artık parola tek başına yetmez
    r = await client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert r.status_code == 200 and r.json()["status"] == "mfa_required"
    mfa_token = r.json()["mfa_token"]

    wrong = await client.post("/api/v1/auth/login/mfa", json={"mfa_token": mfa_token, "code": "123456"})
    if pyotp.TOTP(secret).now() != "123456":
        assert wrong.status_code == 401

    done = await client.post("/api/v1/auth/login/mfa", json={"mfa_token": mfa_token, "code": pyotp.TOTP(secret).now()})
    assert done.status_code == 200 and done.json()["status"] == "ok"

    # Gizli anahtar DB'de şifreli saklanır
    await db.refresh(user)
    assert user.totp_enabled and secret.encode() not in (user.totp_secret_enc or b"")


async def test_role_change_invalidates_existing_access_token(client, db):
    admin = await make_user(db, UserRole.SUPER_ADMIN)
    kadikoy = await get_district(db, "Kadıköy")
    target = await make_user(db, UserRole.DISTRICT_ADMIN, province_id=34, district_id=kadikoy.id)

    admin_token = await login(client, admin.email)
    target_token = await login(client, target.email)
    assert (await client.get("/api/v1/auth/me", headers=auth(target_token))).status_code == 200

    r = await client.patch(
        f"/api/v1/users/{target.id}", headers=auth(admin_token), json={"role": "PROVINCE_ADMIN", "province_id": 34}
    )
    assert r.status_code == 200, r.text
    assert r.json()["role"] == "PROVINCE_ADMIN" and r.json()["district_id"] is None

    # Eski token'daki rol/bölge artık geçersiz
    assert (await client.get("/api/v1/auth/me", headers=auth(target_token))).status_code == 401

    change = (
        await db.execute(
            select(AuditLog).where(AuditLog.entity_id == str(target.id), AuditLog.action == "user.role_change")
        )
    ).scalar_one()
    assert change.before["role"] == "DISTRICT_ADMIN" and change.after["role"] == "PROVINCE_ADMIN"
    assert change.actor_user_id == admin.id


async def test_change_own_password_revokes_other_sessions(client, db):
    kadikoy = await get_district(db, "Kadıköy")
    user = await make_user(db, UserRole.VOLUNTEER, province_id=34, district_id=kadikoy.id)
    other = await client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    other_cookie = other.cookies[COOKIE]
    client.cookies.clear()
    token = await login(client, user.email)
    client.cookies.clear()

    url, h = "/api/v1/auth/password", auth(token)
    wrong = await client.post(url, headers=h, json={"current_password": "yanlis", "new_password": "YeniParola-2027"})
    assert wrong.status_code == 400
    weak = await client.post(url, headers=h, json={"current_password": TEST_PASSWORD, "new_password": "kisa"})
    assert weak.status_code == 400
    ok = await client.post(url, headers=h, json={"current_password": TEST_PASSWORD, "new_password": "YeniParola-2027"})
    assert ok.status_code == 204 and COOKIE in ok.cookies
    new_cookie = ok.cookies[COOKIE]

    client.cookies.clear()
    client.cookies.set(COOKIE, other_cookie)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 401, "diğer oturum kapanmalı"
    client.cookies.clear()
    client.cookies.set(COOKIE, new_cookie)
    assert (await client.post("/api/v1/auth/refresh")).status_code == 200, "bu tarayıcı devam etmeli"
    client.cookies.clear()

    bad = await client.post("/api/v1/auth/login", json={"email": user.email, "password": TEST_PASSWORD})
    assert bad.status_code == 401
    await login(client, user.email, "YeniParola-2027")
    client.cookies.clear()
    logged = (
        await db.execute(
            select(AuditLog).where(AuditLog.action == "auth.password_changed", AuditLog.entity_id == str(user.id))
        )
    ).scalar_one_or_none()
    assert logged is not None
