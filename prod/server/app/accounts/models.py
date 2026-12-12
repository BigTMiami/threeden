import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import BigInteger, CheckConstraint, DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base
from app.core.ids import uuid7


class Account(Base):
    __tablename__ = "accounts"
    __table_args__ = (
        # Email is unique whatever its capitals; it's kept as typed.
        Index("accounts_email_lower_key", text("lower(email)"), unique=True),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    username: Mapped[str] = mapped_column(String(20), unique=True)  # always lowercase
    email: Mapped[str] = mapped_column(String(254))
    name: Mapped[str] = mapped_column(String(100))
    password_hash: Mapped[str] = mapped_column(String(200))
    # Your profile (Cycle 19): a line about you, the color behind your
    # initials ("#3366CC"; none: the apps pick one), and your photo (an
    # account_photos row; not a foreign key, so the two tables don't
    # point at each other).
    bio: Mapped[str] = mapped_column(String(300), default="", server_default="")
    color: Mapped[str | None] = mapped_column(String(7))
    photo_id: Mapped[uuid.UUID | None] = mapped_column()
    # How you hear about things (app/notifications/settings.py): email "on" or
    # "off"; push "needs" (things that need you) or "all".
    notification_settings: Mapped[dict[str, Any]] = mapped_column(
        JSONB, default=dict, server_default=text("'{}'::jsonb")
    )
    # The admin site (docs/dev_plan_admin.md): a site admin may sign in to
    # it. Only set from the server's terminal (app/tools/make_admin.py).
    is_site_admin: Mapped[bool] = mapped_column(default=False, server_default=text("false"))
    # Suspended by an admin: can't sign in, and nothing is deleted.
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class AccountPhoto(Base):
    """A profile photo (Cycle 19): a 256 × 256 square, in storage under `key`.

    Like a group's files (app/files/models.py), the picture goes straight
    between the app and storage. Deleting a row puts its key in
    `storage_deletions` (the same trigger as `files`), and the worker
    deletes it from storage. Photos no account uses are let go after a day
    (app/files/tidy.py).
    """

    __tablename__ = "account_photos"
    __table_args__ = (CheckConstraint("status IN ('uploading', 'ready')", name="status"),)

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    account_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("accounts.id", ondelete="CASCADE"), index=True
    )
    type: Mapped[str] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(BigInteger)
    key: Mapped[str] = mapped_column(String(300), unique=True)
    status: Mapped[str] = mapped_column(String(10), default="uploading")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
