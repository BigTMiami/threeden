"""How people join groups (invite links, join requests) and the audit log (Cycle 6)

Revision ID: 0004
Revises: 0003
Created: 2026-11-28 16:06:18.403095
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "audit_log",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("space_name", sa.String(length=100), nullable=False),
        sa.Column("actor_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=40), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=True),
        sa.Column(
            "details",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["actor_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["target_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "audit_log_space_created", "audit_log", ["space_id", "created_at"], unique=False
    )
    op.create_table(
        "invites",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=20), nullable=False),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["created_by"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index(
        "invites_one_live_per_space",
        "invites",
        ["space_id"],
        unique=True,
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.create_table(
        "join_requests",
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("space_id", "account_id"),
    )
    op.create_index(
        op.f("ix_join_requests_account_id"), "join_requests", ["account_id"], unique=False
    )
    op.add_column(
        "spaces",
        sa.Column("joining", sa.String(length=20), server_default="invite", nullable=False),
    )
    op.add_column(
        "spaces",
        sa.Column("invite_expiry", sa.String(length=10), server_default="30d", nullable=False),
    )
    op.create_check_constraint(
        "joining", "spaces", "joining IN ('open', 'request', 'invite', 'admins')"
    )
    op.create_check_constraint(
        "invite_expiry", "spaces", "invite_expiry IN ('never', '1d', '7d', '30d')"
    )


def downgrade() -> None:
    op.drop_constraint("invite_expiry", "spaces", type_="check")
    op.drop_constraint("joining", "spaces", type_="check")
    op.drop_column("spaces", "invite_expiry")
    op.drop_column("spaces", "joining")
    op.drop_index(op.f("ix_join_requests_account_id"), table_name="join_requests")
    op.drop_table("join_requests")
    op.drop_index(
        "invites_one_live_per_space",
        table_name="invites",
        postgresql_where=sa.text("revoked_at IS NULL"),
    )
    op.drop_table("invites")
    op.drop_index("audit_log_space_created", table_name="audit_log")
    op.drop_table("audit_log")
