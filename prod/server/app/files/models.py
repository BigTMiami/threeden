"""A group's files and folders (Cycle 15, docs/dev_plan_files.md).

Each Files module on a group's page has its own folders and files, as each
Board has its own posts. A cover picture is a file with no module.

The files themselves are in S3 (storage.py), under `key`. Whenever a row
of `files` is deleted, however it happens (the file, its folder, its module
or the whole group), a database trigger puts its key in
`storage_deletions`, and the worker deletes it from S3 (tidy.py).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.accounts.models import Account
from app.core.db import Base
from app.core.ids import uuid7

MAX_FILE_BYTES = 25 * 1024 * 1024
MAX_GROUP_BYTES = 1024 * 1024 * 1024


class Folder(Base):
    __tablename__ = "folders"
    __table_args__ = (
        ForeignKeyConstraint(
            ["space_id", "module_id"],
            ["page_modules.space_id", "page_modules.id"],
            ondelete="CASCADE",
        ),
        Index("folders_module", "space_id", "module_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    space_id: Mapped[uuid.UUID] = mapped_column()
    module_id: Mapped[str] = mapped_column(String(80))
    # Empty at the top level. Deleting a folder deletes what's inside.
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(200))
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    creator: Mapped[Account | None] = relationship(lazy="joined")


class StoredFile(Base):
    __tablename__ = "files"
    __table_args__ = (
        ForeignKeyConstraint(
            ["space_id", "module_id"],
            ["page_modules.space_id", "page_modules.id"],
            ondelete="CASCADE",
        ),
        CheckConstraint("status IN ('uploading', 'ready')", name="status"),
        Index("files_module", "space_id", "module_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(primary_key=True, default=uuid7)
    # Also its own foreign key, for cover pictures (no module).
    space_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("spaces.id", ondelete="CASCADE"))
    module_id: Mapped[str | None] = mapped_column(String(80))
    folder_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("folders.id", ondelete="CASCADE")
    )
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(200))
    size: Mapped[int] = mapped_column(BigInteger)
    # Where it is in S3 (storage.key_for).
    key: Mapped[str] = mapped_column(String(300), unique=True)
    # "uploading" until the app says it's done and S3 has it; then "ready".
    status: Mapped[str] = mapped_column(String(10), default="uploading")
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("accounts.id", ondelete="SET NULL")
    )
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    uploader: Mapped[Account | None] = relationship(lazy="joined")


class StorageDeletion(Base):
    """A file to delete from S3: filled by the trigger on `files`."""

    __tablename__ = "storage_deletions"

    key: Mapped[str] = mapped_column(String(300), primary_key=True)
    added_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
