"""Event covers (Cycle 18)

Revision ID: 0014
Revises: 0013
Created: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0014"
down_revision: str | None = "0013"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "events",
        sa.Column(
            "cover",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text('\'{"kind": "none"}\''),
        ),
    )


def downgrade() -> None:
    op.drop_column("events", "cover")
