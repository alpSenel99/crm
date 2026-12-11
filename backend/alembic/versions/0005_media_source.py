"""medya: kaynak alanı (staff / inbound)

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("media_assets", sa.Column("source", sa.Text(), nullable=False, server_default="staff"))


def downgrade() -> None:
    op.drop_column("media_assets", "source")
