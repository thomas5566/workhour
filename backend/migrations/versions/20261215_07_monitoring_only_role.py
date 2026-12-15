"""Add a read-only infrastructure monitoring account role.

Revision ID: 20261215_07
Revises: 20261002_06
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_07"
down_revision: str | None = "20261002_06"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "user",
        sa.Column("monitoring_only", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade() -> None:
    op.drop_column("user", "monitoring_only")
