"""kampanya: tekrar deneme zamanı, etkinlik bağlantısı, alıcı durum indeksi

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("campaign_recipients", sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index(
        "ix_campaign_recipients_campaign_status", "campaign_recipients", ["campaign_id", "status", "next_attempt_at"]
    )
    op.add_column(
        "campaigns",
        sa.Column(
            "event_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("events.id", ondelete="SET NULL", name="fk_campaigns_event_id_events"),
            nullable=True,
        ),
    )
    op.add_column("campaigns", sa.Column("error", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("campaigns", "error")
    op.drop_constraint("fk_campaigns_event_id_events", "campaigns", type_="foreignkey")
    op.drop_column("campaigns", "event_id")
    op.drop_index("ix_campaign_recipients_campaign_status", table_name="campaign_recipients")
    op.drop_column("campaign_recipients", "next_attempt_at")
