"""şikâyetler, merciiler ve asistan tanıtım zamanı

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

STATUS = postgresql.ENUM(
    "NEW", "FORWARDED", "REPLIED", "RESOLVED", "CLOSED", name="complaint_status", create_type=False
)
URGENCY = postgresql.ENUM("LOW", "NORMAL", "HIGH", name="urgency", create_type=False)


def _id() -> sa.Column:
    return sa.Column("id", postgresql.UUID(as_uuid=True), server_default=sa.text("gen_random_uuid()"), nullable=False)


def _ts(name: str) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False)


def upgrade() -> None:
    STATUS.create(op.get_bind(), checkfirst=True)
    URGENCY.create(op.get_bind(), checkfirst=True)

    op.create_table(
        "authorities",
        _id(),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("email", sa.Text(), nullable=False),
        sa.Column("categories", postgresql.ARRAY(sa.Text()), server_default="{}", nullable=False),
        sa.Column("notes", sa.Text()),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("province_id", sa.SmallInteger()),
        sa.Column("district_id", sa.Integer()),
        _ts("created_at"),
        _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_authorities"),
        sa.ForeignKeyConstraint(["province_id"], ["provinces.id"], name="fk_authorities_province_id_provinces"),
        sa.ForeignKeyConstraint(["district_id"], ["districts.id"], name="fk_authorities_district_id_districts"),
    )
    op.create_index("ix_authorities_province_id", "authorities", ["province_id"])
    op.create_index("ix_authorities_district_id", "authorities", ["district_id"])

    op.create_table(
        "complaints",
        _id(),
        sa.Column("member_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("conversation_id", postgresql.UUID(as_uuid=True)),
        sa.Column("province_id", sa.SmallInteger()),
        sa.Column("district_id", sa.Integer()),
        sa.Column("category", sa.Text()),
        sa.Column("neighborhood", sa.Text()),
        sa.Column("location_text", sa.Text()),
        sa.Column("urgency", URGENCY, server_default="NORMAL", nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("status", STATUS, server_default="NEW", nullable=False),
        sa.Column("needs_review", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("review_reason", sa.Text()),
        sa.Column("authority_id", postgresql.UUID(as_uuid=True)),
        sa.Column("draft_reply", sa.Text()),
        sa.Column("email_subject", sa.Text()),
        sa.Column("email_body", sa.Text()),
        sa.Column(
            "evidence_asset_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), server_default="{}", nullable=False
        ),
        sa.Column("message_ids", postgresql.ARRAY(postgresql.UUID(as_uuid=True)), server_default="{}", nullable=False),
        sa.Column("ai_confidence", sa.Float()),
        sa.Column("assigned_user_id", postgresql.UUID(as_uuid=True)),
        sa.Column("forwarded_at", sa.DateTime(timezone=True)),
        sa.Column("resolved_at", sa.DateTime(timezone=True)),
        _ts("created_at"),
        _ts("updated_at"),
        sa.PrimaryKeyConstraint("id", name="pk_complaints"),
        sa.ForeignKeyConstraint(
            ["member_id"], ["members.id"], name="fk_complaints_member_id_members", ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["conversation_id"],
            ["conversations.id"],
            name="fk_complaints_conversation_id_conversations",
            ondelete="SET NULL",
        ),
        sa.ForeignKeyConstraint(["province_id"], ["provinces.id"], name="fk_complaints_province_id_provinces"),
        sa.ForeignKeyConstraint(["district_id"], ["districts.id"], name="fk_complaints_district_id_districts"),
        sa.ForeignKeyConstraint(
            ["authority_id"], ["authorities.id"], name="fk_complaints_authority_id_authorities", ondelete="SET NULL"
        ),
        sa.ForeignKeyConstraint(
            ["assigned_user_id"], ["users.id"], name="fk_complaints_assigned_user_id_users", ondelete="SET NULL"
        ),
    )
    op.create_index("ix_complaints_member_id", "complaints", ["member_id"])
    op.create_index("ix_complaints_conversation_id", "complaints", ["conversation_id"])
    op.create_index("ix_complaints_status", "complaints", ["status"])
    op.create_index("ix_complaints_authority_id", "complaints", ["authority_id"])
    op.create_index("ix_complaints_assigned_user_id", "complaints", ["assigned_user_id"])
    op.create_index("ix_complaints_region", "complaints", ["province_id", "district_id"])

    op.add_column("conversations", sa.Column("assistant_intro_sent_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("conversations", "assistant_intro_sent_at")
    op.drop_table("complaints")
    op.drop_table("authorities")
    STATUS.drop(op.get_bind(), checkfirst=True)
    URGENCY.drop(op.get_bind(), checkfirst=True)
