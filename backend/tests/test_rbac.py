"""Veri izolasyonu (bölge kapsamı) ve kullanıcı yönetimi kuralları."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.api.v1.regions import _tr_sort_key
from app.models import AuditLog, Conversation, Member
from app.models.enums import ConversationStatus, UserRole
from app.rbac.scoping import scope_query
from tests.conftest import auth, get_district, login, make_user


@pytest.fixture
async def world(db):
    """İstanbul/Kadıköy, İstanbul/Üsküdar, Ankara/Çankaya'da birer üye + her rolden kullanıcı."""
    kadikoy = await get_district(db, "Kadıköy")
    uskudar = await get_district(db, "Üsküdar")
    cankaya = await get_district(db, "Çankaya")
    tag = f"rbac_{uuid.uuid4().hex[:8]}"

    def member(name: str, d) -> Member:
        return Member(
            full_name=name,
            phone=f"90533{uuid.uuid4().int % 10**7:07d}",
            province_id=d.province_id,
            district_id=d.id,
            tags=[tag],
        )

    m_kad, m_usk, m_can = member("Kadıköylü", kadikoy), member("Üsküdarlı", uskudar), member("Çankayalı", cankaya)
    db.add_all([m_kad, m_usk, m_can])
    await db.commit()

    users = {
        "super": await make_user(db, UserRole.SUPER_ADMIN),
        "il_ist": await make_user(db, UserRole.PROVINCE_ADMIN, province_id=34),
        "il_ank": await make_user(db, UserRole.PROVINCE_ADMIN, province_id=6),
        "ilce_kad": await make_user(db, UserRole.DISTRICT_ADMIN, province_id=34, district_id=kadikoy.id),
        "gonullu_kad": await make_user(db, UserRole.VOLUNTEER, province_id=34, district_id=kadikoy.id),
    }
    # Gönüllüye sadece Kadıköy üyesinin konuşması atanır
    db.add(
        Conversation(
            member_id=m_kad.id,
            province_id=34,
            district_id=kadikoy.id,
            status=ConversationStatus.ASSIGNED,
            assigned_user_id=users["gonullu_kad"].id,
        )
    )
    await db.commit()
    return {
        "tag": tag,
        "members": {"kad": m_kad, "usk": m_usk, "can": m_can},
        "users": users,
        "districts": {"kad": kadikoy, "usk": uskudar, "can": cankaya},
    }


async def _visible(db, user, tag) -> set[str]:
    stmt = scope_query(select(Member.full_name).where(Member.tags.contains([tag])), Member, user)
    return set((await db.execute(stmt)).scalars().all())


@pytest.mark.parametrize(
    ("who", "expected"),
    [
        ("super", {"Kadıköylü", "Üsküdarlı", "Çankayalı"}),
        ("il_ist", {"Kadıköylü", "Üsküdarlı"}),
        ("il_ank", {"Çankayalı"}),
        ("ilce_kad", {"Kadıköylü"}),
        ("gonullu_kad", {"Kadıköylü"}),  # sadece atanmış konuşmanın üyesi
    ],
)
async def test_member_visibility_matrix(db, world, who, expected):
    assert await _visible(db, world["users"][who], world["tag"]) == expected


async def test_volunteer_sees_only_assigned_conversations(db, world):
    vol = world["users"]["gonullu_kad"]
    # Aynı ilçede atanmamış ikinci konuşma
    other = Member(full_name="Atanmamış", phone=f"90533{uuid.uuid4().int % 10**7:07d}", province_id=34,
                   district_id=world["districts"]["kad"].id)  # fmt: skip
    db.add(other)
    await db.flush()
    db.add(Conversation(member_id=other.id, province_id=34, district_id=world["districts"]["kad"].id))
    await db.commit()

    rows = (await db.execute(scope_query(select(Conversation), Conversation, vol))).scalars().all()
    assert {c.member_id for c in rows} == {world["members"]["kad"].id}
    assert await _visible(db, vol, world["tag"]) == {"Kadıköylü"}


async def test_regions_endpoint_scoped(client, world):
    tok = await login(client, world["users"]["ilce_kad"].email)
    provinces = (await client.get("/api/v1/regions/provinces", headers=auth(tok))).json()
    assert [p["name"] for p in provinces] == ["İstanbul"]
    districts = (await client.get("/api/v1/regions/provinces/34/districts", headers=auth(tok))).json()
    assert [d["name"] for d in districts] == ["Kadıköy"]
    other = (await client.get("/api/v1/regions/provinces/6/districts", headers=auth(tok))).json()
    assert other == []

    tok_il = await login(client, world["users"]["il_ist"].email)
    names = [
        d["name"] for d in (await client.get("/api/v1/regions/provinces/34/districts", headers=auth(tok_il))).json()
    ]
    # Türkçe alfabetik sıra: Ü, U'dan sonra ve V'den önce gelir; Ç, C ile D arasında
    assert names == sorted(names, key=_tr_sort_key)
    assert names.index("Kadıköy") < names.index("Üsküdar")
    assert {"Kadıköy", "Üsküdar"} <= set(names)


def test_turkish_sort_key():
    words = ["Üsküdar", "Çatalca", "Zeytinburnu", "Ceyhan", "Ilgaz", "İnegöl", "Şile", "Sarıyer", "Uşak", "Dikili"]
    assert sorted(words, key=_tr_sort_key) == [
        "Ceyhan", "Çatalca", "Dikili", "Ilgaz", "İnegöl", "Sarıyer", "Şile", "Uşak", "Üsküdar", "Zeytinburnu",
    ]  # fmt: skip


async def test_out_of_scope_user_detail_is_404(client, world):
    tok = await login(client, world["users"]["il_ist"].email)
    r = await client.get(f"/api/v1/users/{world['users']['il_ank'].id}", headers=auth(tok))
    assert r.status_code == 404  # varlığı sızdırmamak için 403 değil
    r = await client.get(f"/api/v1/users/{world['users']['ilce_kad'].id}", headers=auth(tok))
    assert r.status_code == 200


async def test_user_management_rules(client, db, world):
    u = world["users"]
    kad, can = world["districts"]["kad"], world["districts"]["can"]
    il_tok = await login(client, u["il_ist"].email)
    ilce_tok = await login(client, u["ilce_kad"].email)
    vol_tok = await login(client, u["gonullu_kad"].email)

    def body(role: str, **kw):
        return {"email": f"yeni-{uuid.uuid4().hex[:8]}@test.example", "full_name": "Yeni Kullanıcı",
                "password": "Guclu-Parola-2026", "role": role, **kw}  # fmt: skip

    # İl sorumlusu başka ile ilçe sorumlusu atayamaz
    r = await client.post("/api/v1/users", headers=auth(il_tok), json=body("DISTRICT_ADMIN", district_id=can.id))
    assert r.status_code == 403
    # İl sorumlusu kendi iline ilçe sorumlusu atayabilir; il bilgisi ilçeden türetilir
    r = await client.post("/api/v1/users", headers=auth(il_tok), json=body("DISTRICT_ADMIN", district_id=kad.id))
    assert r.status_code == 201, r.text
    assert r.json()["province_id"] == 34
    # İl sorumlusu başka bir il sorumlusu / merkez yöneticisi oluşturamaz
    r = await client.post("/api/v1/users", headers=auth(il_tok), json=body("SUPER_ADMIN"))
    assert r.status_code == 403
    # İlçe sorumlusu sadece kendi ilçesine gönüllü ekleyebilir
    r = await client.post("/api/v1/users", headers=auth(ilce_tok), json=body("VOLUNTEER", district_id=kad.id))
    assert r.status_code == 201
    created_id = r.json()["id"]
    r = await client.post(
        "/api/v1/users", headers=auth(ilce_tok), json=body("VOLUNTEER", district_id=world["districts"]["usk"].id)
    )
    assert r.status_code == 403
    # İl ile ilçe uyuşmazlığı
    r = await client.post(
        "/api/v1/users", headers=auth(il_tok), json=body("DISTRICT_ADMIN", province_id=6, district_id=kad.id)
    )
    assert r.status_code == 400
    # Gönüllü kullanıcı listesine erişemez
    assert (await client.get("/api/v1/users", headers=auth(vol_tok))).status_code == 403
    # İlçe sorumlusu kendi rolünü değiştiremez
    r = await client.patch(f"/api/v1/users/{u['ilce_kad'].id}", headers=auth(ilce_tok), json={"role": "PROVINCE_ADMIN"})
    assert r.status_code == 403

    entry = (
        await db.execute(select(AuditLog).where(AuditLog.action == "user.create", AuditLog.entity_id == created_id))
    ).scalar_one()
    assert entry.actor_user_id == u["ilce_kad"].id and entry.district_id == kad.id


async def test_audit_log_access_scoped(client, world):
    u = world["users"]
    # Kayıt üretmek için birer giriş
    ist_tok = await login(client, u["il_ist"].email)
    await login(client, u["il_ank"].email)
    ilce_tok = await login(client, u["ilce_kad"].email)

    r = await client.get("/api/v1/audit-logs", headers=auth(ist_tok), params={"limit": 500})
    assert r.status_code == 200
    provinces = {item["province_id"] for item in r.json()["items"]}
    assert provinces == {34}

    assert (await client.get("/api/v1/audit-logs", headers=auth(ilce_tok))).status_code == 403
