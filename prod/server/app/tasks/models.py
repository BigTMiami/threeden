"""Task lists, tasks, who's on each task, and "Remind me" (Cycle 11).

Mirrors the prototype's task shape (web/js/modules/todo/todo-data.js). Each
list is one Tasks module on a group's page, or your own list ("My tasks").
docs/dev_plan_3.md, Cycle 11's design note, has the details.

    repeat    '' (no), 'daily', 'weekly', 'monthly': ticking it off brings it
              back with the next due date
    priority  '' (none), 'high', 'medium', 'low'

Deleting a task sets `deleted_at`; Undo (restore) clears it.
"""

import uuid
from datetime import date, datetime
from typing import Any

from sqlalchemy import CheckConstraint, Date, DateTime, ForeignKey, Index, String, Text, func
from sqlalchemy import text as sql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.accounts.models import Account
from app.core.db import Base
from app.core.ids import uuid7
from app.spaces.models import Space

PRIORITIES = ("", "high", "medium", "low")
REPEATS = ("", "daily", "weekly", "monthly")
LEADS = ("morning", "evening")


class TaskList(Base):
    __tablename__ = "task_lists"
    __table_args__ = (
        # A group's list has a group; your own list has an owner. Never both.
        CheckConstraint("(space_id IS NULL) <> (owner_id IS NULL)", name="group_or_owner"),
        # One list of your own each.
        Index(
            "task_lists_one_each",
            "owner_id",
            unique=True,
            postgresql_where=sql("owner_id IS NOT NULL"),
        ),
        Index("task_lists_space", "space_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    space_id: Mapped[uuid.UUID | None] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"))
    owner_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(100))
    # The website's Board view: {"view": "board", "columns": [{id, title}]}.
    # Kept as it's sent, for Kanban in the next plan.
    board: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=sql("'{}'::jsonb")
    )
    version: Mapped[int] = mapped_column(default=1)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    space: Mapped[Space | None] = relationship(lazy="joined")
    tasks: Mapped[list["Task"]] = relationship(
        lazy="selectin",
        cascade="all, delete-orphan",
        back_populates="task_list",
        order_by="Task.created_at",
    )


class Task(Base):
    __tablename__ = "tasks"
    __table_args__ = (
        CheckConstraint(f"priority IN {PRIORITIES}", name="priority"),
        CheckConstraint(f"repeat IN {REPEATS}", name="repeat"),
        Index("tasks_list", "list_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    list_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("task_lists.id", ondelete="CASCADE"))
    text: Mapped[str] = mapped_column(String(500))
    done: Mapped[bool] = mapped_column(default=False)
    done_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    done_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    due: Mapped[date | None] = mapped_column(Date)
    priority: Mapped[str] = mapped_column(String(10), default="")
    notes: Mapped[str] = mapped_column(Text, default="")
    # [{"id": "...", "text": "...", "done": false}], saved with the task.
    subtasks: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB, default=list, server_default=sql("'[]'::jsonb")
    )
    repeat: Mapped[str] = mapped_column(String(10), default="")
    # How many times a repeating task has been done, and the due date it had
    # before the last time (so Undo can put it back).
    done_count: Mapped[int] = mapped_column(default=0)
    last_done_due: Mapped[date | None] = mapped_column(Date)
    # The Board view's column and the card's color (Kanban, next plan).
    column_id: Mapped[str] = mapped_column(String(100), default="")
    color: Mapped[str] = mapped_column(String(20), default="")
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Goes up when the task is edited (not when it's ticked off or someone
    # takes it), so two people editing at once can tell.
    version: Mapped[int] = mapped_column(default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    task_list: Mapped[TaskList] = relationship(lazy="joined", back_populates="tasks")
    creator: Mapped[Account | None] = relationship(lazy="joined", foreign_keys=[created_by])
    editor: Mapped[Account | None] = relationship(lazy="joined", foreign_keys=[updated_by])
    assignees: Mapped[list["TaskAssignee"]] = relationship(
        lazy="selectin", cascade="all, delete-orphan", order_by="TaskAssignee.assigned_at"
    )


class TaskAssignee(Base):
    """Someone on a task. Assigned by someone else, they're waiting
    (`accepted` false) until they say yes; No takes them off."""

    __tablename__ = "task_assignees"

    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    accepted: Mapped[bool] = mapped_column(default=False)
    assigned_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )

    account: Mapped[Account] = relationship(lazy="joined", foreign_keys=[account_id])


class TaskReminder(Base):
    """ "Remind me": at 9 am on the day it's due (`morning`) or 6 pm the evening
    before (`evening`), in `time_zone`. `sent_for` is the due date it was last
    sent for, so a new due date sends it again."""

    __tablename__ = "task_reminders"
    __table_args__ = (CheckConstraint(f"lead IN {LEADS}", name="lead"),)

    task_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("tasks.id", ondelete="CASCADE"), primary_key=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), primary_key=True
    )
    lead: Mapped[str] = mapped_column(String(10))
    time_zone: Mapped[str] = mapped_column(String(64))
    sent_for: Mapped[date | None] = mapped_column(Date)
