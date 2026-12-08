"""A group's Board and Forum: posts, comments, threads, replies, and their notifications (Cycle 13)

Revision ID: 0009
Revises: 0008
Created: 2026-12-07 23:14:44.602274
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD_TYPES = ("upnext", "events", "calendar", "todo", "note")
TYPES = (*OLD_TYPES, "announcements", "forum")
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
)
KINDS = (
    *OLD_KINDS,
    "board_post",
    "board_comment",
    "board_also_commented",
    "forum_thread",
    "forum_reply",
    "mentioned",
)


def upgrade() -> None:
    op.create_table(
        "board_posts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.String(length=80), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("pinned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("pinned_by", sa.Uuid(), nullable=True),
        sa.Column("pin_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["author_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["pinned_by"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["space_id", "module_id"],
            ["page_modules.space_id", "page_modules.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("board_posts_module", "board_posts", ["space_id", "module_id"], unique=False)
    op.create_table(
        "forum_threads",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("module_id", sa.String(length=80), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("tag", sa.String(length=40), nullable=False),
        sa.Column("pinned", sa.Boolean(), nullable=False),
        sa.Column("locked", sa.Boolean(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_reply_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["author_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["space_id", "module_id"],
            ["page_modules.space_id", "page_modules.id"],
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "forum_threads_module", "forum_threads", ["space_id", "module_id"], unique=False
    )
    op.create_table(
        "board_comments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["author_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["post_id"], ["board_posts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(op.f("ix_board_comments_post_id"), "board_comments", ["post_id"], unique=False)
    op.create_table(
        "board_likes",
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["post_id"], ["board_posts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("post_id", "account_id"),
    )
    op.create_table(
        "board_seen",
        sa.Column("post_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["post_id"], ["board_posts.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("post_id", "account_id"),
    )
    op.create_table(
        "forum_follows",
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["thread_id"], ["forum_threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("thread_id", "account_id"),
    )
    op.create_table(
        "forum_replies",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("author_id", sa.Uuid(), nullable=True),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.Column("edited_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted", sa.Boolean(), nullable=False),
        sa.ForeignKeyConstraint(["author_id"], ["accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["parent_id"], ["forum_replies.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["thread_id"], ["forum_threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_forum_replies_thread_id"), "forum_replies", ["thread_id"], unique=False
    )
    op.create_table(
        "forum_seen",
        sa.Column("thread_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("seen_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["account_id"], ["accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["thread_id"], ["forum_threads.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("thread_id", "account_id"),
    )
    op.add_column(
        "page_modules",
        sa.Column(
            "settings",
            postgresql.JSONB(astext_type=sa.Text()),
            server_default=sa.text("'{}'::jsonb"),
            nullable=False,
        ),
    )
    # Pages can have a Board and a Forum; notifications have new kinds.
    op.drop_constraint("type", "page_modules", type_="check")
    op.create_check_constraint("type", "page_modules", f"type IN {TYPES}")
    op.drop_constraint("kind", "notifications", type_="check")
    op.create_check_constraint("kind", "notifications", f"kind IN {KINDS}")


def downgrade() -> None:
    op.execute(f"DELETE FROM notifications WHERE kind NOT IN {OLD_KINDS}")
    op.drop_constraint("kind", "notifications", type_="check")
    op.create_check_constraint("kind", "notifications", f"kind IN {OLD_KINDS}")
    op.execute(f"DELETE FROM page_modules WHERE type NOT IN {OLD_TYPES}")
    op.drop_constraint("type", "page_modules", type_="check")
    op.create_check_constraint("type", "page_modules", f"type IN {OLD_TYPES}")
    op.drop_column("page_modules", "settings")
    op.drop_table("forum_seen")
    op.drop_index(op.f("ix_forum_replies_thread_id"), table_name="forum_replies")
    op.drop_table("forum_replies")
    op.drop_table("forum_follows")
    op.drop_table("board_seen")
    op.drop_table("board_likes")
    op.drop_index(op.f("ix_board_comments_post_id"), table_name="board_comments")
    op.drop_table("board_comments")
    op.drop_index("forum_threads_module", table_name="forum_threads")
    op.drop_table("forum_threads")
    op.drop_index("board_posts_module", table_name="board_posts")
    op.drop_table("board_posts")
