"""Spaces (groups for now; personal homepages and blogs later), who's in them,
how people get in (invite links, join requests), and the audit log."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.accounts.models import Account
from app.core.db import Base
from app.core.ids import uuid7


class Space(Base):
    __tablename__ = "spaces"
    __table_args__ = (
        CheckConstraint("kind IN ('group', 'personal', 'blog')", name="kind"),
        CheckConstraint("visibility IN ('private', 'public')", name="visibility"),
        CheckConstraint("joining IN ('open', 'request', 'invite', 'admins')", name="joining"),
        CheckConstraint("invite_expiry IN ('never', '1d', '7d', '30d')", name="invite_expiry"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    # The prototype's id for seeded spaces ('juniper'); empty for spaces made on the server.
    slug: Mapped[str | None] = mapped_column(String(60), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="group")
    name: Mapped[str] = mapped_column(String(100))
    description: Mapped[str] = mapped_column(Text, default="")
    visibility: Mapped[str] = mapped_column(String(20), default="private")
    # How people join (the prototype's space.joining; web/js/state/group-access.js):
    # open (right away), request (an admin says yes), invite (any member shares
    # the link), admins (only admins bring people in).
    joining: Mapped[str] = mapped_column(String(20), default="invite", server_default="invite")
    # How long a new invite link works (the prototype's Security tab).
    invite_expiry: Mapped[str] = mapped_column(String(10), default="30d", server_default="30d")
    # Only the permissions this space changed: { permissionId: lowest role }.
    permissions: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        CheckConstraint("role IN ('owner', 'admin', 'member')", name="role"),
        # One owner per space.
        Index(
            "memberships_one_owner",
            "space_id",
            unique=True,
            postgresql_where=text("role = 'owner'"),
        ),
    )

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spaces.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    role: Mapped[str] = mapped_column(String(20), default="member")
    # You muted this group: no notifications about its new events.
    muted: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    joined_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    account: Mapped[Account] = relationship(lazy="joined")


class Invite(Base):
    """A group's invite link (`#join-<code>`). One live link per group: making a
    new one, or turning it off, sets `revoked_at` on the old one."""

    __tablename__ = "invites"
    __table_args__ = (
        Index(
            "invites_one_live_per_space",
            "space_id",
            unique=True,
            postgresql_where=text("revoked_at IS NULL"),
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    space_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"))
    code: Mapped[str] = mapped_column(String(20), unique=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Empty: it doesn't expire.
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    creator: Mapped[Account | None] = relationship(lazy="joined")


class JoinRequest(Base):
    """Someone asking to join a group whose joining is 'request'. Saying yes
    makes a membership and deletes this; saying no, or taking it back, deletes it."""

    __tablename__ = "join_requests"

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spaces.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    account: Mapped[Account] = relationship(lazy="joined")


class SpaceInvitation(Base):
    """Someone already on 3den, invited to a group by a member (Cycle 17).
    Saying yes makes a membership and deletes this; saying no, or the
    invitation being cancelled, deletes it."""

    __tablename__ = "space_invitations"

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spaces.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    invited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    account: Mapped[Account] = relationship(lazy="joined", foreign_keys=[account_id])
    inviter: Mapped[Account | None] = relationship(lazy="joined", foreign_keys=[invited_by])


class AuditEntry(Base):
    """A sensitive change in a group (architecture.md §8.2): who did what, to whom.

    `space_id` has no foreign key and `space_name` is copied, so a deleted
    group's entries stay. People are SET NULL if their account goes.
    """

    __tablename__ = "audit_log"
    __table_args__ = (Index("audit_log_space_created", "space_id", "created_at"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    space_id: Mapped[uuid.UUID]
    space_name: Mapped[str] = mapped_column(String(100))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    action: Mapped[str] = mapped_column(String(40))
    target_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    # What changed: {"from": …, "to": …}, or for several fields {"name": {"from": …, "to": …}}.
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    actor: Mapped[Account | None] = relationship(foreign_keys=[actor_id], lazy="joined")
    target: Mapped[Account | None] = relationship(foreign_keys=[target_id], lazy="joined")
