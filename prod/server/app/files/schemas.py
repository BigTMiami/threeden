"""What the Files endpoints take and give back (Cycle 15)."""

import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.files.models import MAX_FILE_BYTES, MAX_GROUP_BYTES
from app.spaces.schemas import Person

NAME = Field(min_length=1, max_length=200)
# "image/jpeg", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
CONTENT_TYPE = r"^[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,99}/[A-Za-z0-9][A-Za-z0-9!#$&^_.+-]{0,99}$"


def _clean_name(name: str) -> str:
    """No line breaks or other control characters, and no spaces at the ends."""
    cleaned = "".join(ch for ch in name if ch >= " " and ch != "\x7f").strip()
    if not cleaned:
        raise ValueError("A name needs at least one letter or number.")
    return cleaned


class FolderIn(BaseModel):
    id: uuid.UUID | None = Field(
        default=None, description="Made by the app, so sending twice is safe"
    )
    name: str = NAME
    parent_id: uuid.UUID | None = Field(default=None, description="Empty: the top level")

    _name = field_validator("name")(_clean_name)


class FolderChanges(BaseModel):
    """Only what's sent changes. `parent_id: null` moves it to the top level."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    parent_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, name: str | None) -> str | None:
        return None if name is None else _clean_name(name)


class UploadIn(BaseModel):
    id: uuid.UUID | None = Field(
        default=None, description="Made by the app, so sending twice is safe"
    )
    name: str = NAME
    size: int = Field(ge=0, description=f"Bytes; at most {MAX_FILE_BYTES}")
    type: str = Field(default="application/octet-stream", description="Such as image/jpeg")
    folder_id: uuid.UUID | None = Field(default=None, description="Empty: the top level")

    _name = field_validator("name")(_clean_name)

    @field_validator("type")
    @classmethod
    def _type(cls, value: str) -> str:
        value = value.strip().lower()
        return value if re.match(CONTENT_TYPE, value) else "application/octet-stream"


class CoverUploadIn(BaseModel):
    id: uuid.UUID | None = None
    name: str = NAME
    size: int = Field(ge=0)
    type: str = Field(description="image/jpeg, image/png, image/webp or image/gif")

    _name = field_validator("name")(_clean_name)


class FileChanges(BaseModel):
    """Only what's sent changes. `folder_id: null` moves it to the top level."""

    name: str | None = Field(default=None, min_length=1, max_length=200)
    folder_id: uuid.UUID | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, name: str | None) -> str | None:
        return None if name is None else _clean_name(name)


class MoveIn(BaseModel):
    """Where to move it: a folder's id, or nothing (or null) for the top level."""

    to: uuid.UUID | None = None


class ItemAllowed(BaseModel):
    edit: bool = Field(description="Rename and move")
    delete: bool


class FolderOut(BaseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    name: str
    created_by: Person | None
    created_at: datetime
    allowed: ItemAllowed


class FileOut(BaseModel):
    id: uuid.UUID
    space_id: uuid.UUID
    module_id: str | None
    folder_id: uuid.UUID | None
    name: str
    type: str
    size: int
    status: Literal["uploading", "ready"]
    uploaded_by: Person | None
    created_at: datetime
    updated_at: datetime
    allowed: ItemAllowed


class UploadOut(BaseModel):
    """Send the file to `url` as a form (POST, multipart/form-data): every
    one of `fields`, then the file itself as `file`, last. Then tell the
    server it's done (POST /files/{id}/done)."""

    file: FileOut
    url: str
    fields: dict[str, str]
    expires_at: datetime


class FilesAllowed(BaseModel):
    add: bool = Field(description="Upload, make folders, rename and move (createInVault)")
    moderate: bool = Field(description="Delete other people's files and folders")


class FilesOut(BaseModel):
    space_id: uuid.UUID
    module_id: str
    folders: list[FolderOut]
    files: list[FileOut] = Field(description="Ready files only, A–Z")
    used: int = Field(description="Bytes the group uses, in every module and the cover")
    limit: int = Field(default=MAX_GROUP_BYTES, description="Bytes the group may use")
    max_file: int = Field(default=MAX_FILE_BYTES)
    ready: bool = Field(description="False where Files isn't set up (no storage)")
    allowed: FilesAllowed


class LinkOut(BaseModel):
    url: str
    expires_at: datetime
