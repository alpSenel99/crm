"""Test altyapısı.

- Saf birim testleri (telefon, Türkçe, izin matrisi, JWT) veritabanı gerektirmez.
- `db` / `client` fixture'ı kullanan testler TEST_DATABASE_URL'deki PostgreSQL'i kullanır;
  oturum başında şema sıfırdan kurulur (downgrade base → upgrade head).
  Veritabanına ulaşılamazsa bu testler açık bir mesajla atlanır.
"""

from __future__ import annotations

import asyncio
import os
import uuid
from collections.abc import AsyncIterator
from pathlib import Path

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-0123456789-abcdefghijklmnop")

from app.core.config import get_settings  # noqa: E402
from app.core.security import hash_password  # noqa: E402
from app.models import District, Province, User  # noqa: E402
from app.models.enums import UserRole  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]
TEST_PASSWORD = "TestParola123!"
_PASSWORD_HASH = hash_password(TEST_PASSWORD)


def _test_db_url() -> str:
    s = get_settings()
    if s.test_database_url:
        return s.test_database_url
    base, _, name = s.database_url.rpartition("/")
    return f"{base}/{name}_test"


def _run_alembic(url: str, *commands: tuple[str, str]) -> None:
    from alembic.config import Config

    from alembic import command

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    for cmd, rev in commands:
        getattr(command, cmd)(cfg, rev)


@pytest.fixture(scope="session")
def test_db_url() -> str:
    url = _test_db_url()

    async def _ping() -> None:
        engine = create_async_engine(url)
        try:
            async with engine.connect():
                pass
        finally:
            await engine.dispose()

    try:
        asyncio.run(asyncio.wait_for(_ping(), timeout=5))
    except Exception as e:  # noqa: BLE001
        pytest.skip(f"Test veritabanına ulaşılamadı ({type(e).__name__}): docker compose ile çalıştırın.")
    return url


@pytest.fixture(scope="session")
def migrated_db(test_db_url: str) -> str:
    # Temiz başlangıç + migration'ın iki yönde de çalıştığının kanıtı:
    # (mevcut) → base → head → base → head
    _run_alembic(
        test_db_url,
        ("downgrade", "base"),
        ("upgrade", "head"),
        ("downgrade", "base"),
        ("upgrade", "head"),
    )
    return test_db_url


@pytest.fixture(scope="session")
async def sessionmaker_(migrated_db: str) -> AsyncIterator[async_sessionmaker[AsyncSession]]:
    engine = create_async_engine(migrated_db)
    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as db:
        await _seed_minimal_regions(db)
    yield maker
    await engine.dispose()


@pytest.fixture
async def db(sessionmaker_: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncSession]:
    async with sessionmaker_() as session:
        yield session


@pytest.fixture
async def client(sessionmaker_: async_sessionmaker[AsyncSession]) -> AsyncIterator[AsyncClient]:
    from app.db.session import get_db
    from app.main import app

    async def _override() -> AsyncIterator[AsyncSession]:
        async with sessionmaker_() as session:
            yield session

    app.dependency_overrides[get_db] = _override
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
    app.dependency_overrides.clear()


# ------------------------------------------------------------------ yardımcılar
REGIONS = {
    "İstanbul": (34, ["Kadıköy", "Üsküdar", "Bakırköy"]),
    "Ankara": (6, ["Çankaya", "Keçiören"]),
}


async def _seed_minimal_regions(db: AsyncSession) -> None:
    from sqlalchemy.dialects.postgresql import insert

    for pname, (pid, districts) in REGIONS.items():
        await db.execute(insert(Province).values(id=pid, name=pname, slug=pname.lower()).on_conflict_do_nothing())
        for d in districts:
            await db.execute(insert(District).values(province_id=pid, name=d).on_conflict_do_nothing())
    await db.commit()


async def get_district(db: AsyncSession, name: str) -> District:
    return (await db.execute(select(District).where(District.name == name))).scalar_one()


async def make_user(
    db: AsyncSession,
    role: UserRole,
    *,
    province_id: int | None = None,
    district_id: int | None = None,
    email: str | None = None,
) -> User:
    user = User(
        email=email or f"{role.value.lower()}-{uuid.uuid4().hex[:8]}@test.example",
        full_name=f"Test {role.value}",
        password_hash=_PASSWORD_HASH,
        role=role,
        province_id=province_id,
        district_id=district_id,
    )
    db.add(user)
    await db.commit()
    await db.refresh(user)
    return user


async def login(client: AsyncClient, email: str, password: str = TEST_PASSWORD) -> str:
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


def auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


# ------------------------------------------------------------------ WhatsApp / Faz 2-3 ortak fixture'lar
@pytest.fixture(autouse=True)
def mock_client():
    from app.whatsapp.client import MockClient, set_whatsapp_client

    client = MockClient(get_settings())
    set_whatsapp_client(client)
    yield client
    set_whatsapp_client(None)


@pytest.fixture
async def ctx(db, client):
    kadikoy = await get_district(db, "Kadıköy")
    cankaya = await get_district(db, "Çankaya")
    users = {
        "super": await make_user(db, UserRole.SUPER_ADMIN),
        "il_ist": await make_user(db, UserRole.PROVINCE_ADMIN, province_id=34),
        "ilce_kad": await make_user(db, UserRole.DISTRICT_ADMIN, province_id=34, district_id=kadikoy.id),
        "gonullu": await make_user(db, UserRole.VOLUNTEER, province_id=34, district_id=kadikoy.id),
    }
    tokens = {k: await login(client, u.email) for k, u in users.items()}
    return {"users": users, "tokens": tokens, "kadikoy": kadikoy, "cankaya": cankaya}


@pytest.fixture(autouse=True)
def assistant_queue(monkeypatch) -> list[tuple[str, float]]:
    """Asistan görevleri gerçek kuyruğa gitmez; (konuşma_id, bekleme) olarak toplanır."""
    from app.workers import tasks

    calls: list[tuple[str, float]] = []
    task = getattr(tasks, "process_conversation_task", None)
    if task is not None:
        monkeypatch.setattr(task, "apply_async", lambda args, countdown=0, **kw: calls.append((args[0], countdown)))
    return calls


@pytest.fixture(autouse=True)
def mock_ai():
    from app.ai import MockAiProvider, set_ai_provider

    provider = MockAiProvider()
    set_ai_provider(provider)
    yield provider
    set_ai_provider(None)


@pytest.fixture(autouse=True)
def mock_mailer():
    from app.services.mailer import MockMailer, set_mailer

    mailer = MockMailer()
    set_mailer(mailer)
    yield mailer
    set_mailer(None)
