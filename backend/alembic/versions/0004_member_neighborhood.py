"""üyeler: mahalle alanı

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("members", sa.Column("neighborhood", sa.Text(), nullable=True))
    op.create_index("ix_members_neighborhood", "members", ["neighborhood"])


def downgrade() -> None:
    op.drop_index("ix_members_neighborhood", table_name="members")
    op.drop_column("members", "neighborhood")
