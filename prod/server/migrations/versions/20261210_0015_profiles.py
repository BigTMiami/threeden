"""Profiles: bio, color and photo (Cycle 19)

Revision ID: 0015
Revises: 0014
Created: 2026-12-10
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0015"
down_revision: str | None = "0014"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("accounts", sa.Column("bio", sa.String(300), nullable=False, server_default=""))
    op.add_column("accounts", sa.Column("color", sa.String(7), nullable=True))
    op.add_column("accounts", sa.Column("photo_id", sa.Uuid(), nullable=True))
    op.create_table(
        "account_photos",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "account_id",
            sa.Uuid(),
            sa.ForeignKey("accounts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("type", sa.String(200), nullable=False),
        sa.Column("size", sa.BigInteger(), nullable=False),
        sa.Column("key", sa.String(300), nullable=False, unique=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.CheckConstraint("status IN ('uploading', 'ready')", name="status"),
    )
    op.create_index("ix_account_photos_account_id", "account_photos", ["account_id"])
    # The same as for `files` (migration 0010): a deleted photo's key goes
    # in storage_deletions, and the worker deletes it from storage.
    op.execute(
        "CREATE TRIGGER account_photos_queue_deletion AFTER DELETE ON account_photos "
        "FOR EACH ROW EXECUTE FUNCTION files_queue_deletion()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER account_photos_queue_deletion ON account_photos")
    op.drop_index("ix_account_photos_account_id", "account_photos")
    op.drop_table("account_photos")
    op.drop_column("accounts", "photo_id")
    op.drop_column("accounts", "color")
    op.drop_column("accounts", "bio")
