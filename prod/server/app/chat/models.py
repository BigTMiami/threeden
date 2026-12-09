"""Conversations and their messages, reactions and read state, and blocks (Cycle 14).

Three kinds of conversation:

    direct   two people (found again by `direct_key`, never made twice)
    small    a few people someone picked, with an optional name
    group    a group's Chat module: everyone in the group, always

For direct and small conversations, `conversation_members` says who's in
it. In a group's chat, the group's members are, and their rows here only
hold how far they've read. docs/dev_plan_3.md, Cycle 14's design note, has
the rest.

Deleting a message sets `deleted_at` and empties its words.
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    Text,
    UniqueConstraint,
    func,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.accounts.models import Account
from app.core.db import Base
from app.core.ids import uuid7

KINDS = ("direct", "small", "group")
REACTIONS = ("👍", "❤️", "😂", "🎉")


class Conversation(Base):
    __tablename__ = "conversations"
    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS}", name="kind"),
        # A group's chat has its group and module; the others have neither.
        CheckConstraint(
            "(kind = 'group') = (space_id IS NOT NULL AND module_id IS NOT NULL)", name="group_chat"
        ),
        CheckConstraint("(kind = 'direct') = (direct_key IS NOT NULL)", name="direct_key"),
        UniqueConstraint("space_id", "module_id", name="conversations_module"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    kind: Mapped[str] = mapped_column(String(10))
    name: Mapped[str] = mapped_column(String(100), default="")
    space_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"))
    module_id: Mapped[str | None] = mapped_column(String(80))
    # "<smaller account id>:<larger account id>", so there's one per pair.
    direct_key: Mapped[str | None] = mapped_column(String(80), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    last_message_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Changes when it's renamed or someone leaves (so a live message goes out).
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    members: Mapped[list["ConversationMember"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )


class ConversationMember(Base):
    __tablename__ = "conversation_members"

    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Left a small conversation (empty while in it).
    left_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # How far they've read: the newest message they've seen's created_at.
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A group's chat: shown on their Home (Cycle 16). They can hide it.
    on_home: Mapped[bool] = mapped_column(Boolean, server_default=true(), default=True)

    conversation: Mapped[Conversation] = relationship(back_populates="members")
    account: Mapped[Account] = relationship(lazy="joined")


class Message(Base):
    __tablename__ = "messages"
    __table_args__ = (Index("messages_conversation_created", "conversation_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    author_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    body: Mapped[str] = mapped_column(Text, default="")
    # The message this one quotes (↩ Reply).
    reply_to_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    author: Mapped[Account | None] = relationship(lazy="joined")
    reply_to: Mapped["Message | None"] = relationship(remote_side=[id], lazy="joined")
    reactions: Mapped[list["MessageReaction"]] = relationship(
        cascade="all, delete-orphan", lazy="selectin", order_by="MessageReaction.created_at"
    )


class MessageReaction(Base):
    __tablename__ = "message_reactions"
    __table_args__ = (CheckConstraint(f"emoji IN {REACTIONS}", name="emoji"),)

    message_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    emoji: Mapped[str] = mapped_column(String(10), primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Block(Base):
    """`account_id` blocked `blocked_id`. They aren't told."""

    __tablename__ = "blocks"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    blocked_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    blocked: Mapped[Account] = relationship(foreign_keys=[blocked_id], lazy="joined")
