"""A group's page: its tabs, cover and modules, and Documents' words (Cycle 12)

Revision ID: 0008
Revises: 0007
Created: 2026-12-07 21:56:53.320578
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "pages",
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("tabs", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column(
            "cover",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text('\'{"kind": "none"}\'::jsonb'),
            nullable=False,
        ),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.Uuid(), nullable=True),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["space_id"], ["spaces.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by"], ["accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("space_id"),
    )
    op.create_table(
        "page_modules",
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("id", sa.String(length=80), nullable=False),
        sa.Column("tab", sa.String(length=40), nullable=False),
        sa.Column("position", sa.Integer(), nullable=False),
        sa.Column("type", sa.String(length=20), nullable=False),
        sa.Column("title", sa.String(length=100), nullable=False),
        sa.Column("span", sa.Integer(), nullable=False),
        sa.Column("rows", sa.Integer(), nullable=False),
        sa.Column("list_id", sa.Uuid(), nullable=True),
        sa.Column("doc_title", sa.String(length=200), nullable=False),
        sa.Column("doc_html", sa.Text(), nullable=False),
        sa.Column("doc_version", sa.Integer(), nullable=False),
        sa.Column("doc_edited_by", sa.Uuid(), nullable=True),
        sa.Column("doc_edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint("(type = 'todo') = (list_id IS NOT NULL)", name="tasks_have_a_list"),
        sa.CheckConstraint("type IN ('upnext', 'events', 'calendar', 'todo', 'note')", name="type"),
        sa.CheckConstraint("rows BETWEEN 5 AND 40", name="rows"),
        sa.CheckConstraint("span BETWEEN 3 AND 12", name="span"),
        sa.ForeignKeyConstraint(["created_by"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["doc_edited_by"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["list_id"], ["task_lists.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["space_id"], ["pages.space_id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("space_id", "id"),
    )


def downgrade() -> None:
    op.drop_table("page_modules")
    op.drop_table("pages")
