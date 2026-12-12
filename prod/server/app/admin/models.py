"""The admin site's tables (docs/dev_plan_admin.md).

- admin_log: every change an admin makes. Rows can't be changed or deleted
  (a trigger refuses), and nothing points at an account, so entries outlive
  the people in them.
- account_activity: which days each person used 3den, and from what (web or
  ios). Never what they did.
- activity_monthly: activity older than a year, summed up with no names.
- server_errors: requests the API failed (500s), for the Infrastructure page.
- versions_seen: each version the API ran, and when, for the deploy history.
- admin_cache: answers from AWS (costs, backups, email), kept for a while so
  each page view doesn't ask AWS again.
- admin_alerts: which warning emails went out, and when, so each goes once a day.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.ids import uuid7


class AdminLogEntry(Base):
    __tablename__ = "admin_log"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    # Who did it: copied, so the entry stays if their account goes.
    admin_id: Mapped[uuid.UUID | None] = mapped_column()
    admin_name: Mapped[str] = mapped_column(String(100))
    # "person_made", "person_suspended", "group_deleted", …
    action: Mapped[str] = mapped_column(String(40))
    # To what: "person", "group" or "invite", its id, and its name then.
    target_kind: Mapped[str] = mapped_column(String(20), default="")
    target_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    target_label: Mapped[str] = mapped_column(String(200), default="")
    details: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )


class AccountActivity(Base):
    __tablename__ = "account_activity"

    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    day: Mapped[date] = mapped_column(Date, primary_key=True, index=True)
    client: Mapped[str] = mapped_column(String(10), primary_key=True)  # web, ios
    # The hours (UTC) they used it that day: bit 0 is 00:00–00:59, bit 23 is 23:00–23:59.
    hours: Mapped[int] = mapped_column(Integer, default=0)


class ActivityMonthly(Base):
    __tablename__ = "activity_monthly"

    month: Mapped[date] = mapped_column(Date, primary_key=True)  # the 1st
    client: Mapped[str] = mapped_column(String(10), primary_key=True)
    people: Mapped[int] = mapped_column(Integer)


class ServerError(Base):
    __tablename__ = "server_errors"

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), index=True
    )
    method: Mapped[str] = mapped_column(String(10))
    path: Mapped[str] = mapped_column(String(300))
    status: Mapped[int] = mapped_column(Integer)
    # The exception's type and message, cut short.
    error: Mapped[str] = mapped_column(String(300), default="")


class VersionSeen(Base):
    __tablename__ = "versions_seen"

    version: Mapped[str] = mapped_column(String(40), primary_key=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )


class AdminCache(Base):
    __tablename__ = "admin_cache"

    key: Mapped[str] = mapped_column(String(40), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class AdminAlert(Base):
    __tablename__ = "admin_alerts"

    kind: Mapped[str] = mapped_column(String(40), primary_key=True)
    last_sent_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
