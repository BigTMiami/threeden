"""Making and editing events: co-hosts, the waitlist, who changed it, deleting (Cycle 7)

Revision ID: 0005
Revises: 0004
Created: 2026-11-29 23:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0005"
down_revision: str | None = "0004"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("events", sa.Column("updated_by", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "events_updated_by_fkey", "events", "accounts", ["updated_by"], ["id"], ondelete="SET NULL"
    )
    op.add_column("events", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_table(
        "event_cohosts",
        sa.Column("event_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["event_id"], ["events.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("event_id", "account_id"),
    )
    op.create_index(
        op.f("ix_event_cohosts_account_id"), "event_cohosts", ["account_id"], unique=False
    )
    op.drop_constraint("answer", "event_rsvps", type_="check")
    op.create_check_constraint(
        "answer", "event_rsvps", "answer IN ('going', 'maybe', 'no', 'waitlist')"
    )


def downgrade() -> None:
    op.execute("DELETE FROM event_rsvps WHERE answer = 'waitlist'")
    op.drop_constraint("answer", "event_rsvps", type_="check")
    op.create_check_constraint("answer", "event_rsvps", "answer IN ('going', 'maybe', 'no')")
    op.drop_index(op.f("ix_event_cohosts_account_id"), table_name="event_cohosts")
    op.drop_table("event_cohosts")
    op.drop_column("events", "deleted_at")
    op.drop_constraint("events_updated_by_fkey", "events", type_="foreignkey")
    op.drop_column("events", "updated_by")
