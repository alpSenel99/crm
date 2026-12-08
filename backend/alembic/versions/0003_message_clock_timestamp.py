"""mesajlar: created_at varsayılanı clock_timestamp()

now() işlem başlangıç zamanını döndürür; bir webhook işleminde gelen mesaj ve botun yanıtları aynı zaman
damgasını alıp gelen kutusunda karışık sıralanıyordu. clock_timestamp() gerçek ekleme anını verir.

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003"
down_revision: str | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.alter_column("messages", "created_at", server_default=sa.text("clock_timestamp()"))


def downgrade() -> None:
    op.alter_column("messages", "created_at", server_default=sa.text("now()"))
