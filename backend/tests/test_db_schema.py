"""Şema, migration, append-only kurallar ve seed testleri (PostgreSQL gerektirir)."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.models import AuditLog, ConsentEvent, Member, Template, User
from app.models.enums import ConsentAction, UserRole
from tests.conftest import get_district


async def test_migration_at_head(db):
    # migrated_db fixture'ı base → head → base → head döngüsünü zaten çalıştırdı
    version = (await db.execute(text("SELECT version_num FROM alembic_version"))).scalar_one()
    assert version == "0008"


async def test_expected_tables_exist(db):
    rows = await db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public' ORDER BY tablename"))
    tables = {r[0] for r in rows}
    expected = {
        "provinces", "districts", "users", "refresh_tokens", "members", "consent_events", "segments",
        "events", "event_attendances", "volunteer_applications", "import_jobs", "media_assets", "templates",
        "campaigns", "campaign_recipients", "conversations", "messages", "internal_notes", "webhook_events",
        "flows", "flow_runs", "tasks", "notifications", "audit_logs", "ai_usage", "alembic_version",
    }  # fmt: skip
    assert expected <= tables


async def test_audit_log_is_append_only(db):
    db.add(AuditLog(actor_role="SYSTEM", action="test.append_only"))
    await db.commit()
    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text("UPDATE audit_logs SET action = 'tampered' WHERE action = 'test.append_only'"))
    await db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text("DELETE FROM audit_logs WHERE action = 'test.append_only'"))
    await db.rollback()
    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text("TRUNCATE audit_logs"))
    await db.rollback()


async def test_consent_events_are_append_only(db):
    kadikoy = await get_district(db, "Kadıköy")
    m = Member(
        full_name="Rıza Test", phone=f"90532{uuid.uuid4().int % 10**7:07d}", province_id=34, district_id=kadikoy.id
    )
    db.add(m)
    await db.flush()
    db.add(ConsentEvent(member_id=m.id, action=ConsentAction.OPT_IN, source="test"))
    await db.commit()
    with pytest.raises(DBAPIError, match="append-only"):
        await db.execute(text("UPDATE consent_events SET source = 'x' WHERE member_id = :id"), {"id": m.id})
    await db.rollback()


async def test_member_phone_unique_but_null_allowed(db):
    phone = f"90532{uuid.uuid4().int % 10**7:07d}"
    db.add(Member(full_name="Bir", phone=phone))
    await db.commit()
    db.add(Member(full_name="İki", phone=phone))
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()
    # Anonimleştirilmiş (phone NULL) birden fazla üye olabilir
    db.add_all([Member(full_name="Anonim Üye", phone=None), Member(full_name="Anonim Üye", phone=None)])
    await db.commit()


async def test_user_role_region_check_constraints(db):
    db.add(User(email=f"x-{uuid.uuid4().hex[:6]}@t.example", full_name="X", password_hash="x",
                role=UserRole.DISTRICT_ADMIN, province_id=34, district_id=None))  # fmt: skip
    with pytest.raises(IntegrityError, match="district_scoped_region"):
        await db.commit()
    await db.rollback()
    db.add(User(email=f"y-{uuid.uuid4().hex[:6]}@t.example", full_name="Y", password_hash="x",
                role=UserRole.SUPER_ADMIN, province_id=34))  # fmt: skip
    with pytest.raises(IntegrityError, match="super_admin_no_region"):
        await db.commit()
    await db.rollback()


async def test_carousel_must_be_marketing(db):
    db.add(Template(name=f"hatali_carousel_{uuid.uuid4().hex[:6]}", category="UTILITY", kind="CAROUSEL", components=[]))
    with pytest.raises(IntegrityError, match="carousel_marketing_only"):
        await db.commit()
    await db.rollback()


async def test_turkish_text_roundtrip(db):
    name = "İpek Işıl Şükrü Ğğ Çağlayan Öztürk Ümraniye"
    m = Member(full_name=name, phone=f"90532{uuid.uuid4().int % 10**7:07d}", tags=["gönüllü", "İletişim"])
    db.add(m)
    await db.commit()
    member_id = m.id
    db.expire_all()  # DB'den yeniden okumaya zorla (kimlik haritasındaki kopyaya güvenme)
    got = (await db.execute(select(Member).where(Member.id == member_id))).scalar_one()
    assert got.full_name == name
    assert got.tags == ["gönüllü", "İletişim"]
    hit = (await db.execute(select(Member.id).where(Member.tags.contains(["gönüllü"])))).scalars().all()
    assert member_id in hit


async def test_seed_is_idempotent(db, monkeypatch):
    from app.core.config import get_settings
    from app.seed.runner import run_seed

    monkeypatch.setattr(get_settings(), "seed_admin_email", "seed-admin@test.example")
    first = await run_seed(db)
    second = await run_seed(db)
    assert first.counts == second.counts
    assert first.counts["provinces"] == 81
    assert first.counts["districts"] == 973
    assert first.counts["templates"] == 10
    assert first.counts["flows"] == 4
    assert second.created_credentials == []  # ikinci çalıştırmada yeni kullanıcı yok

    kadikoy_admin = (await db.execute(select(User).where(User.email == "ilce.kadikoy@example.org"))).scalar_one()
    assert kadikoy_admin.role == UserRole.DISTRICT_ADMIN
    no_consent = (
        await db.execute(select(func.count()).select_from(Member).where(Member.opt_in_status.is_(False)))
    ).scalar_one()
    assert no_consent > 0, "KVKK kapısı testleri için rızasız demo üye olmalı"
