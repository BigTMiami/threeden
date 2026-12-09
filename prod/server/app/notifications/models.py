"""Notifications (the bell's rows), delivery jobs (email and push), and the
iPhones that get pushes (Cycle 9; docs/dev_plan_notifications.md, design note).

One row per person per thing that happened. The bell groups them when it
reads them (bell.py), so the grouping rule can change with no data changes.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy import text as sql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.accounts.models import Account
from app.auth.models import AuthSession
from app.core.db import Base
from app.core.ids import uuid7
from app.spaces.models import Space

KINDS = (
    "event_added",  # a new event in your group
    "event_invited",  # you're invited to an event
    "cohost_added",  # you're made a co-host
    "event_changed",  # an event you're going to changed time or place
    "event_cancelled",  # an event you're going to was deleted
    "waitlist_promoted",  # a spot opened and you moved up
    "join_requested",  # someone asks to join a group you run
    "join_accepted",  # your request to join was accepted
    "group_invited",  # a member invited you to a group (Cycle 17)
    "rsvp",  # someone answered your event (bell only)
    "task_assigned",  # someone asked you to do a task
    "task_declined",  # someone said no to a task you asked them to do (bell only)
    "task_due",  # Remind me: a task of yours is due
    "board_post",  # a new post on a group's Board (bell only)
    "board_comment",  # a comment on your Board post
    "board_also_commented",  # another comment on a post you commented on (bell only)
    "forum_thread",  # a new Forum thread, when the Forum tells everyone (bell only)
    "forum_reply",  # a reply in a thread you follow (bell only)
    "mentioned",  # someone @mentioned you in a post, comment, thread or reply
    "message",  # a message to you, or an @mention in a group's chat: a push only, not in the bell
)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        CheckConstraint(f"kind IN {KINDS}", name="kind"),
        Index("notifications_account_created", "account_id", "created_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    # Who it's for.
    account_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("accounts.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(30))
    # Who did it (empty when no one did, like moving up from the waitlist).
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    space_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"))
    event_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("events.id", ondelete="CASCADE"))
    task_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("tasks.id", ondelete="CASCADE"))
    # Written when it's made, so it keeps saying what happened then.
    text: Mapped[str] = mapped_column(String(500))
    # What the text was made from (the event's title, the group's name, an
    # RSVP's answer), for grouped lines and for pushes.
    data: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=sql("'{}'::jsonb")
    )
    # Rows with the same key, from different people, within three days of the
    # newest, show as one line in the bell (e.g. "rsvp:going:<event id>").
    group_key: Mapped[str | None] = mapped_column(String(100))
    # Emailed and pushed when it happens (subject to settings); otherwise bell only.
    needs_you: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    actor: Mapped[Account | None] = relationship(foreign_keys=[actor_id], lazy="joined")
    space: Mapped[Space | None] = relationship(lazy="joined")


class Job(Base):
    """One email or one push for the worker to send (app/worker.py)."""

    __tablename__ = "jobs"
    __table_args__ = (
        CheckConstraint("kind IN ('email', 'push')", name="kind"),
        CheckConstraint("outcome IN ('sent', 'skipped', 'failed')", name="outcome"),
        # The worker's question: what's due and not done?
        Index("jobs_due", "run_at", postgresql_where=sql("done_at IS NULL")),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    kind: Mapped[str] = mapped_column(String(10))
    notification_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("notifications.id", ondelete="CASCADE"), index=True
    )
    run_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    tries: Mapped[int] = mapped_column(default=0)
    last_error: Mapped[str | None] = mapped_column(Text)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(10))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    notification: Mapped[Notification] = relationship(lazy="joined")


class Device(Base):
    """An iPhone that gets pushes. It belongs to a sign-in: signing out
    deletes it (sessions.revoke), and the worker only uses devices whose
    sign-in is still live."""

    __tablename__ = "devices"
    __table_args__ = (CheckConstraint("environment IN ('sandbox', 'production')", name="env"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    session_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("sessions.id", ondelete="CASCADE"), index=True
    )
    # Apple's device token, as hex. One phone, one token: a new sign-in on the
    # same phone takes it over.
    token: Mapped[str] = mapped_column(String(200), unique=True)
    # Which of Apple's servers the token is for: sandbox (run from Xcode) or
    # production (TestFlight and the App Store).
    environment: Mapped[str] = mapped_column(String(20))
    app_version: Mapped[str] = mapped_column(String(40), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    session: Mapped[AuthSession] = relationship(lazy="joined")
