"""Kullanım:  python -m app.seed"""

from __future__ import annotations

import asyncio

from app.db.session import get_engine, get_sessionmaker
from app.seed.runner import run_seed


async def main() -> None:
    async with get_sessionmaker()() as db:
        report = await run_seed(db)
    await get_engine().dispose()

    print("=" * 64)
    print("SEED TAMAMLANDI")
    for table, count in report.counts.items():
        print(f"  {table:<20} {count}")
    if report.created_credentials:
        print("-" * 64)
        print("YENİ OLUŞTURULAN KULLANICILAR (parolalar yalnızca bir kez gösterilir):")
        for role, email, password in report.created_credentials:
            print(f"  {role:<16} {email:<32} {password}")
    print("=" * 64)


if __name__ == "__main__":
    asyncio.run(main())
