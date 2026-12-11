"""karar ağacı: "Yeni Üye / Gönüllü Yönlendirme" akışı yalnızca tam eşleşmeyle tetiklenir

"Merhaba, sokağımızda…" gibi bir şikâyet cümlesi artık bu akışı başlatmaz, yapay zekâ asistanına gider;
yalnızca "merhaba", "selam" gibi tek başına yazılan anahtar kelimeler akışa girer.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-11
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

FLOW_KEY = "yeni_uye_gonullu_yonlendirme"


def _set_match(old: str, new: str) -> None:
    op.execute(
        sa.text(
            "UPDATE flows SET trigger_config = jsonb_set(trigger_config, '{match}', to_jsonb(CAST(:new AS text))) "
            "WHERE key = :key AND trigger_config->>'match' = :old"
        ).bindparams(key=FLOW_KEY, old=old, new=new)
    )


def upgrade() -> None:
    _set_match("contains_normalized", "exact_normalized")


def downgrade() -> None:
    _set_match("exact_normalized", "contains_normalized")
