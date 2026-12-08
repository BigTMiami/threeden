"""A group's Forum: threads, replies, who follows what, and what's new
(Cycle 13).

Each Forum is a module on the group's page (app/pages); its settings (tags,
who can start threads and reply, whether new threads tell everyone, and the
guidelines) are on that module's row. The website's shape is the model
(web/js/modules/forum/forum-data.js). docs/dev_plan_3.md, Cycle 13's design
note, has the rest.

Replies nest: `parent_id` is the reply being answered. Deleting a reply that
others answered keeps it as "[deleted]" (`deleted`); one with no answers
goes. Deleting a thread sets `deleted_at`.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.accounts.models import Account
from app.core.db import Base


class ForumThread(Base):
    __tablename__ = "forum_threads"
    __table_args__ = (
        ForeignKeyConstraint(
            ["space_id", "module_id"],
            ["page_modules.space_id", "page_modules.id"],
            ondelete="CASCADE",
        ),
        Index("forum_threads_module", "space_id", "module_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    space_id: Mapped[uuid.UUID] = mapped_column()
    module_id: Mapped[str] = mapped_column(String(80))
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(200))
    body: Mapped[str] = mapped_column(Text, default="")
    tag: Mapped[str] = mapped_column(String(40), default="")
    pinned: Mapped[bool] = mapped_column(default=False)
    locked: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    author: Mapped[Account | None] = relationship(lazy="joined")
    replies: Mapped[list["ForumReply"]] = relationship(
        back_populates="thread", order_by="ForumReply.created_at", cascade="all, delete-orphan"
    )
    follows: Mapped[list["ForumFollow"]] = relationship(cascade="all, delete-orphan")
    seen: Mapped[list["ForumSeen"]] = relationship(cascade="all, delete-orphan")


class ForumReply(Base):
    __tablename__ = "forum_replies"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("forum_threads.id", ondelete="CASCADE"), index=True
    )
    # The reply this one answers; empty for a reply to the thread itself.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("forum_replies.id", ondelete="SET NULL")
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Kept as "[deleted]", because others answered it.
    deleted: Mapped[bool] = mapped_column(default=False)

    thread: Mapped[ForumThread] = relationship(back_populates="replies")
    author: Mapped[Account | None] = relationship(lazy="joined")


class ForumFollow(Base):
    __tablename__ = "forum_follows"

    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("forum_threads.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )


class ForumSeen(Base):
    __tablename__ = "forum_seen"

    thread_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("forum_threads.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
