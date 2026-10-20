"""Searchable recording metadata; existing unindexed values stay unknown."""

import sqlalchemy as sa
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("capsules", sa.Column("fixture", sa.String(80), nullable=True))
    op.add_column("capsules", sa.Column("complete", sa.Boolean(), nullable=True))
    op.add_column("capsules", sa.Column("failure_signature", sa.String(64), nullable=True))
    op.create_index("ix_capsules_failure_signature", "capsules", ["failure_signature"])


def downgrade() -> None:
    op.drop_index("ix_capsules_failure_signature", table_name="capsules")
    for name in ("failure_signature", "complete", "fixture"):
        op.drop_column("capsules", name)
