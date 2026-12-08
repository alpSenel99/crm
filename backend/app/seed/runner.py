"""Idempotent seed: iki kez çalıştırmak kopya üretmez (doğal anahtarlar üzerinden upsert)."""

from __future__ import annotations

import json
import random
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from importlib import resources
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.crypto import random_password
from app.core.security import hash_password
from app.models import (
    ConsentEvent,
    Conversation,
    District,
    Event,
    EventAttendance,
    Flow,
    Member,
    Province,
    Template,
    User,
)
from app.models.enums import (
    AttendanceStatus,
    ConsentAction,
    ConversationStatus,
    MembershipStatus,
    TemplateStatus,
    UserRole,
)
from app.services import audit
from app.utils.phone import normalize_phone
from app.utils.turkish import search_key, slugify


@dataclass
class SeedReport:
    created_credentials: list[tuple[str, str, str]] = field(default_factory=list)  # (rol, e-posta, parola)
    counts: dict[str, int] = field(default_factory=dict)


def _load(name: str) -> Any:
    return json.loads(resources.files("app.seed").joinpath("data", name).read_text(encoding="utf-8"))


# ---------------------------------------------------------------- bölgeler
async def seed_regions(db: AsyncSession) -> None:
    data = _load("iller_ilceler.json")
    for p in data:
        stmt = insert(Province).values(id=p["id"], name=p["name"], slug=slugify(p["name"]))
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[Province.id], set_={"name": p["name"], "slug": stmt.excluded.slug}
            )
        )
    await db.flush()
    rows = [{"province_id": p["id"], "name": d} for p in data for d in p["districts"]]
    await db.execute(insert(District).values(rows).on_conflict_do_nothing(constraint="uq_districts_province_name"))


async def district_id(db: AsyncSession, province: str, district: str) -> tuple[int, int]:
    row = (
        await db.execute(
            select(District.province_id, District.id)
            .join(Province, Province.id == District.province_id)
            .where(Province.name == province, District.name == district)
        )
    ).one()
    return row[0], row[1]


# ---------------------------------------------------------------- kullanıcılar
async def _ensure_user(
    db: AsyncSession,
    report: SeedReport,
    *,
    email: str,
    full_name: str,
    role: UserRole,
    province_id: int | None = None,
    district_id: int | None = None,
    password: str | None = None,
) -> User:
    user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
    if user is not None:
        return user
    password = password or random_password()
    user = User(
        email=email,
        full_name=full_name,
        password_hash=hash_password(password),
        role=role,
        province_id=province_id,
        district_id=district_id,
    )
    db.add(user)
    await db.flush()
    report.created_credentials.append((role.value, email, password))
    await audit.log(
        db,
        actor=None,
        action="user.create",
        entity_type="user",
        entity_id=user.id,
        province_id=province_id,
        district_id=district_id,
        after={"email": email, "role": role.value, "source": "seed"},
    )
    return user


async def seed_users(db: AsyncSession, report: SeedReport, demo: bool) -> dict[str, User]:
    s = get_settings()
    users: dict[str, User] = {}
    users["admin"] = await _ensure_user(
        db,
        report,
        email=s.seed_admin_email,
        full_name="Merkez Yöneticisi",
        role=UserRole.SUPER_ADMIN,
        password=s.seed_admin_password,
    )
    if not demo:
        return users

    ist = (await db.execute(select(Province.id).where(Province.name == "İstanbul"))).scalar_one()
    ank = (await db.execute(select(Province.id).where(Province.name == "Ankara"))).scalar_one()
    _, kadikoy = await district_id(db, "İstanbul", "Kadıköy")
    _, cankaya = await district_id(db, "Ankara", "Çankaya")

    users["il_istanbul"] = await _ensure_user(
        db,
        report,
        email="il.istanbul@example.org",
        full_name="Gülşen Ağaoğlu",
        role=UserRole.PROVINCE_ADMIN,
        province_id=ist,
    )
    users["il_ankara"] = await _ensure_user(
        db,
        report,
        email="il.ankara@example.org",
        full_name="İsmail Öztürk",
        role=UserRole.PROVINCE_ADMIN,
        province_id=ank,
    )
    users["ilce_kadikoy"] = await _ensure_user(
        db,
        report,
        email="ilce.kadikoy@example.org",
        full_name="Şükrü Çağlayan",
        role=UserRole.DISTRICT_ADMIN,
        province_id=ist,
        district_id=kadikoy,
    )
    users["ilce_cankaya"] = await _ensure_user(
        db,
        report,
        email="ilce.cankaya@example.org",
        full_name="Ümran Işık",
        role=UserRole.DISTRICT_ADMIN,
        province_id=ank,
        district_id=cankaya,
    )
    users["gonullu_kadikoy"] = await _ensure_user(
        db,
        report,
        email="gonullu.kadikoy@example.org",
        full_name="Çağrı Güneş",
        role=UserRole.VOLUNTEER,
        province_id=ist,
        district_id=kadikoy,
    )
    return users


# ---------------------------------------------------------------- demo üyeler
FIRST_NAMES = [
    "Ayşe",
    "Mehmet",
    "Şükrü",
    "İpek",
    "Gülşen",
    "Çağlar",
    "Özge",
    "Ümit",
    "Işıl",
    "Doğan",
    "Gökçe",
    "Ilgaz",
    "Şeyma",
    "Barış",
    "Çiğdem",
    "Ömer",
    "Büşra",
    "İlker",
    "Sevgül",
    "Ufuk",
]
LAST_NAMES = [
    "Yılmaz",
    "Öztürk",
    "Çelik",
    "Şahin",
    "Doğan",
    "Ağaoğlu",
    "Güneş",
    "Işık",
    "Kılıç",
    "Özdemir",
    "Arslan",
    "Çağlayan",
    "Ünal",
    "Erdoğdu",
    "Gündüz",
    "Kaçar",
    "Şimşek",
    "Türkmen",
    "Uğurlu",
    "Akgül",
]
INTERESTS = ["gençlik", "kadın", "çevre", "eğitim", "sosyal yardım", "saha", "dijital", "kültür-sanat"]
TAGS = ["aktif", "yeni_uye", "sandık_görevlisi", "gonullu", "etkinlik_katilacak", "meclis_uyesi_aday"]
ROLE_TITLES = [None, None, None, "Mahalle Temsilcisi", "Gençlik Kolu Üyesi", "Kadın Kolu Üyesi", "Yönetim Kurulu Üyesi"]
DEMO_DISTRICTS = [
    ("İstanbul", "Kadıköy", 14),
    ("İstanbul", "Üsküdar", 8),
    ("İstanbul", "Beşiktaş", 6),
    ("Ankara", "Çankaya", 12),
    ("Ankara", "Keçiören", 6),
    ("İzmir", "Konak", 8),
    ("İzmir", "Karşıyaka", 6),
]


async def seed_members(db: AsyncSession, users: dict[str, User]) -> list[Member]:
    rng = random.Random(20261208)  # deterministik: her çalıştırmada aynı demo veri
    members: list[Member] = []
    seq = 0
    now = datetime.now(UTC)
    for province, district, count in DEMO_DISTRICTS:
        prov_id, dist_id = await district_id(db, province, district)
        for _ in range(count):
            seq += 1
            # 0555 000 xx xx — kurgusal aralık
            phone = normalize_phone(f"0555000{seq:04d}")
            full_name = f"{rng.choice(FIRST_NAMES)} {rng.choice(LAST_NAMES)}"
            opt_in = rng.random() > 0.2  # ~%20 rızasız: KVKK kapısını test etmek için
            existing = (await db.execute(select(Member).where(Member.phone == phone))).scalar_one_or_none()
            if existing is not None:
                members.append(existing)
                continue
            m = Member(
                full_name=full_name,
                search_key=search_key(full_name),
                phone=phone,
                province_id=prov_id,
                district_id=dist_id,
                membership_status=rng.choice(
                    [MembershipStatus.ACTIVE] * 6 + [MembershipStatus.PASSIVE, MembershipStatus.PROSPECT]
                ),
                membership_no=f"TR-{prov_id:02d}-{seq:06d}",
                membership_date=date(2020, 1, 1) + timedelta(days=rng.randint(0, 2000)),
                role_title=rng.choice(ROLE_TITLES),
                interests=sorted(rng.sample(INTERESTS, rng.randint(1, 3))),
                tags=sorted(rng.sample(TAGS, rng.randint(0, 2))),
                opt_in_status=opt_in,
                opt_in_timestamp=now - timedelta(days=rng.randint(1, 300)) if opt_in else None,
                opt_in_source="seed" if opt_in else None,
                created_by=users["admin"].id,
            )
            db.add(m)
            await db.flush()
            if opt_in:
                db.add(
                    ConsentEvent(
                        member_id=m.id,
                        action=ConsentAction.OPT_IN,
                        source="seed",
                        evidence={"not": "Demo veri — gerçek rıza kaydı değildir."},
                    )
                )
            members.append(m)
    return members


# ---------------------------------------------------------------- şablonlar
async def seed_templates(db: AsyncSession, admin: User) -> None:
    mock = get_settings().whatsapp_mock_mode
    for t in _load("templates.json"):
        values = {
            "name": t["name"],
            "language": "tr",
            "category": t["category"],
            "kind": t["kind"],
            "parameter_format": t["parameter_format"],
            "components": t["components"],
            "variable_mapping": t["variable_mapping"],
            # Mock modda onaylı kabul edilir; gerçek modda Meta onayına gönderilmesi gerekir
            "status": TemplateStatus.APPROVED if mock else TemplateStatus.DRAFT,
            "created_by": admin.id,
        }
        stmt = insert(Template).values(**values)
        await db.execute(
            stmt.on_conflict_do_update(
                constraint="uq_templates_name_language",
                set_={
                    "category": stmt.excluded.category,
                    "kind": stmt.excluded.kind,
                    "parameter_format": stmt.excluded.parameter_format,
                    "components": stmt.excluded.components,
                    "variable_mapping": stmt.excluded.variable_mapping,
                },
            )
        )


# ---------------------------------------------------------------- karar ağaçları
async def seed_flows(db: AsyncSession, admin: User) -> None:
    for f in _load("flows.json"):
        values = {
            "key": f["key"],
            "name": f["name"],
            "description": f["description"],
            "is_system": f["is_system"],
            "is_active": f["is_active"],
            "priority": f["priority"],
            "trigger_config": f["trigger_config"],
            "draft_graph": f["graph"],
            "published_graph": f["graph"],
            "published_version": 1,
            "created_by": admin.id,
        }
        stmt = insert(Flow).values(**values)
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=[Flow.key],
                set_={k: stmt.excluded[k] for k in ("name", "description", "is_system", "priority", "trigger_config")},
            )
        )


# ---------------------------------------------------------------- etkinlik + gelen kutusu örneği
async def seed_events(db: AsyncSession, users: dict[str, User], members: list[Member]) -> None:
    specs = [
        (
            "Ocak Ayı İlçe Toplantısı",
            "İstanbul",
            "Kadıköy",
            "Kadıköy İlçe Başkanlığı, Moda Cad. No:1",
            "Yerel seçim hazırlıkları ve mahalle çalışmaları",
            "Şükrü Çağlayan",
        ),
        (
            "Çankaya Mahalle Buluşması",
            "Ankara",
            "Çankaya",
            "Kızılay Kültür Merkezi",
            "Kentsel dönüşüm ve ulaşım sorunları",
            "Ümran Işık",
        ),
    ]
    base = datetime.now(UTC).replace(hour=16, minute=0, second=0, microsecond=0) + timedelta(days=10)
    for i, (name, prov, dist, loc, agenda, contact) in enumerate(specs):
        prov_id, dist_id = await district_id(db, prov, dist)
        event = (
            await db.execute(select(Event).where(Event.name == name, Event.district_id == dist_id))
        ).scalar_one_or_none()
        if event is None:
            event = Event(
                name=name,
                province_id=prov_id,
                district_id=dist_id,
                starts_at=base + timedelta(days=7 * i),
                location=loc,
                agenda=agenda,
                contact_person=contact,
                created_by=users["admin"].id,
            )
            db.add(event)
            await db.flush()
        local = [m for m in members if m.district_id == dist_id][:4]
        for j, m in enumerate(local):
            await db.execute(
                insert(EventAttendance)
                .values(
                    event_id=event.id,
                    member_id=m.id,
                    status=AttendanceStatus.GOING if j % 3 else AttendanceStatus.NOT_GOING,
                    source="seed",
                )
                .on_conflict_do_nothing()
            )

    # Gönüllüye atanmış örnek konuşma (gelen kutusu ve RBAC demosu için)
    volunteer = users.get("gonullu_kadikoy")
    if volunteer is not None:
        kadikoy_member = next((m for m in members if m.district_id == volunteer.district_id), None)
        if kadikoy_member is not None:
            exists = (
                await db.execute(select(Conversation.id).where(Conversation.member_id == kadikoy_member.id))
            ).first()
            if exists is None:
                db.add(
                    Conversation(
                        member_id=kadikoy_member.id,
                        province_id=kadikoy_member.province_id,
                        district_id=kadikoy_member.district_id,
                        status=ConversationStatus.ASSIGNED,
                        assigned_user_id=volunteer.id,
                        bot_active=False,
                    )
                )


# ---------------------------------------------------------------- ana akış
async def run_seed(db: AsyncSession) -> SeedReport:
    s = get_settings()
    report = SeedReport()
    await seed_regions(db)
    users = await seed_users(db, report, demo=s.seed_demo_data)
    await seed_templates(db, users["admin"])
    await seed_flows(db, users["admin"])
    if s.seed_demo_data:
        members = await seed_members(db, users)
        await seed_events(db, users, members)
    await db.commit()

    for model in (Province, District, User, Member, ConsentEvent, Template, Flow, Event, EventAttendance, Conversation):
        report.counts[model.__tablename__] = (await db.execute(select(func.count()).select_from(model))).scalar_one()
    return report
