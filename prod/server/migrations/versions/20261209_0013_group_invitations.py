"""Inviting people who are already on 3den to a group (Cycle 17)

Revision ID: 0013
Revises: 0012
Created: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0013"
down_revision: str | None = "0012"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_KINDS = (
    "event_added",
    "event_invited",
    "cohost_added",
    "event_changed",
    "event_cancelled",
    "waitlist_promoted",
    "join_requested",
    "join_accepted",
    "rsvp",
    "task_assigned",
    "task_declined",
    "task_due",
    "board_post",
    "board_comment",
    "board_also_commented",
    "forum_thread",
    "forum_reply",
    "mentioned",
    "message",
)
KINDS = (*OLD_KINDS, "group_invited")


def upgrade() -> None:
    op.create_table(
        "space_invitations",
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("invited_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invited_by"], ["accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("space_id", "account_id"),
    )
    op.create_index("ix_space_invitations_account_id", "space_invitations", ["account_id"])
    # Notifications have a new kind: "Leo invited you to 14 Juniper Lane".
    op.drop_constraint("kind", "notifications", type_="check")
    op.create_check_constraint("kind", "notifications", f"kind IN {KINDS}")


def downgrade() -> None:
    op.execute(f"DELETE FROM notifications WHERE kind NOT IN {OLD_KINDS}")
    op.drop_constraint("kind", "notifications", type_="check")
    op.create_check_constraint("kind", "notifications", f"kind IN {OLD_KINDS}")
    op.drop_index("ix_space_invitations_account_id", table_name="space_invitations")
    op.drop_table("space_invitations")
