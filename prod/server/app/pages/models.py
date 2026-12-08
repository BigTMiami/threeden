"""A group's page: its tabs, its cover, and its modules (Cycle 12).

The website's local shape (web/js/state/store.js) is the model:

    space.tabs     [{id: 'home', name: 'Home'}, {id, name}]   Home first
    space.modules  [{id, type, title, span, rows, tabId, data}]

Here, each module is a row, in order (`position`) within its tab. A
Document's words live on its row too, with a version of their own, so
typing and moving modules don't clash. docs/dev_plan_3.md, Cycle 12's design
note, has the rest.

Removing a module sets `deleted_at`. Sending it back (the website's Undo)
brings it back, words and all.
"""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy import text as sql
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.accounts.models import Account
from app.core.db import Base

HOME = "home"
# The module types the server keeps. Board ("announcements") and Forum came in
# Cycle 13, Files ("vault") in Cycle 15, and Chat in Cycle 14.
TYPES = ("upnext", "events", "calendar", "todo", "note", "announcements", "forum", "vault", "chat")


class Page(Base):
    __tablename__ = "pages"

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("spaces.id", ondelete="CASCADE"), primary_key=True
    )
    # [{"id": "home", "name": "Home"}, …]: Home is always first.
    tabs: Mapped[list[dict[str, Any]]] = mapped_column(JSONB)
    # {"kind": "none"}, {"kind": "preset", "preset": "meadow", "height": "short"},
    # or {"kind": "photo", "file_id": "<id>", "height": "tall"} (Cycle 15).
    cover: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=lambda: {"kind": "none"}, server_default=sql("""'{"kind": "none"}'::jsonb""")
    )
    version: Mapped[int] = mapped_column(default=1)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    modules: Mapped[list["PageModule"]] = relationship(
        back_populates="page", order_by="PageModule.position", cascade="all, delete-orphan"
    )
    updater: Mapped[Account | None] = relationship(foreign_keys=[updated_by])


class PageModule(Base):
    __tablename__ = "page_modules"
    __table_args__ = (
        CheckConstraint(f"type IN {TYPES}", name="type"),
        CheckConstraint("span BETWEEN 3 AND 12", name="span"),
        CheckConstraint("rows BETWEEN 5 AND 40", name="rows"),
        # A Tasks module shows one of the group's lists; nothing else has one.
        CheckConstraint("(type = 'todo') = (list_id IS NOT NULL)", name="tasks_have_a_list"),
    )

    space_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("pages.space_id", ondelete="CASCADE"), primary_key=True
    )
    # Made by the website ("mod-x1y2", "tasks-<list id>", "<group id>--calendar").
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    tab: Mapped[str] = mapped_column(String(40), default=HOME)
    position: Mapped[int] = mapped_column(default=0)
    type: Mapped[str] = mapped_column(String(20))
    title: Mapped[str] = mapped_column(String(100), default="")
    span: Mapped[int] = mapped_column(default=6)
    rows: Mapped[int] = mapped_column(default=10)
    # Deleting the list (for everyone) takes its module with it.
    list_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("task_lists.id", ondelete="CASCADE")
    )
    # A Forum's settings (app/forum/schemas.py, ForumSettings); {} for the rest.
    settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=sql("'{}'::jsonb")
    )
    # A Document's words: cleaned HTML (clean.py), with a version of their own.
    doc_title: Mapped[str] = mapped_column(String(200), default="")
    doc_html: Mapped[str] = mapped_column(Text, default="")
    doc_version: Mapped[int] = mapped_column(default=1)
    doc_edited_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    doc_edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    page: Mapped[Page] = relationship(back_populates="modules")
    doc_editor: Mapped[Account | None] = relationship(foreign_keys=[doc_edited_by])
