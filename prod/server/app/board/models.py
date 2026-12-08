"""A group's Board: posts, comments, likes, and who has seen what (Cycle 13).

Each Board is a module on the group's page (app/pages), so its posts
belong to that module. The website's shape is the model
(web/js/modules/announcements/announcements-data.js). docs/dev_plan_3.md,
Cycle 13's design note, has the rest.

A pin lasts until `pin_until`, or until unpinned when that's empty.
Deleting a post sets `deleted_at`.
"""

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, ForeignKeyConstraint, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.accounts.models import Account
from app.core.db import Base
from app.core.ids import uuid7


class BoardPost(Base):
    __tablename__ = "board_posts"
    __table_args__ = (
        ForeignKeyConstraint(
            ["space_id", "module_id"],
            ["page_modules.space_id", "page_modules.id"],
            ondelete="CASCADE",
        ),
        Index("board_posts_module", "space_id", "module_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    space_id: Mapped[uuid.UUID] = mapped_column()
    module_id: Mapped[str] = mapped_column(String(80))
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    title: Mapped[str] = mapped_column(String(200), default="")
    body: Mapped[str] = mapped_column(Text, default="")
    pinned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pinned_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    # Empty while pinned: pinned until someone unpins it.
    pin_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    author: Mapped[Account | None] = relationship(foreign_keys=[author_id], lazy="joined")
    pinner: Mapped[Account | None] = relationship(foreign_keys=[pinned_by])
    comments: Mapped[list["BoardComment"]] = relationship(
        back_populates="post", order_by="BoardComment.created_at", cascade="all, delete-orphan"
    )
    likes: Mapped[list["BoardLike"]] = relationship(cascade="all, delete-orphan")
    seen: Mapped[list["BoardSeen"]] = relationship(cascade="all, delete-orphan")


class BoardComment(Base):
    __tablename__ = "board_comments"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("board_posts.id", ondelete="CASCADE"), index=True
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    post: Mapped[BoardPost] = relationship(back_populates="comments")
    author: Mapped[Account | None] = relationship(lazy="joined")


class BoardLike(Base):
    __tablename__ = "board_likes"

    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("board_posts.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )


class BoardSeen(Base):
    __tablename__ = "board_seen"

    post_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("board_posts.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
