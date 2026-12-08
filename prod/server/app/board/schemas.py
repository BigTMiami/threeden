"""What the Board endpoints take and give back (Cycle 13)."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator

from app.spaces.schemas import Person

MAX_TEXT = 10_000


def _trim(value: str) -> str:
    return value.strip()


class PinFor(StrEnum):
    """How long a pin lasts (the website's PIN_DURATIONS)."""

    day = "1d"
    three_days = "3d"
    week = "1w"
    two_weeks = "2w"
    forever = "forever"


class PostIn(BaseModel):
    id: uuid.UUID | None = Field(
        default=None, description="Made by the app (sending it again doesn't make a second post)"
    )
    title: str = Field(default="", max_length=200)
    body: str = Field(default="", max_length=MAX_TEXT)

    _trim = field_validator("title", "body")(_trim)


class PostChanges(BaseModel):
    """Only what changes."""

    title: str | None = Field(default=None, max_length=200)
    body: str | None = Field(default=None, max_length=MAX_TEXT)


class PinIn(BaseModel):
    pin: PinFor | None = Field(description="How long; empty unpins it")


class LikeIn(BaseModel):
    like: bool


class SeenIn(BaseModel):
    seen: bool = True


class CommentIn(BaseModel):
    id: uuid.UUID | None = Field(default=None, description="Made by the app")
    body: str = Field(min_length=1, max_length=MAX_TEXT)

    _trim = field_validator("body")(_trim)


class CommentChanges(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_TEXT)


class ItemAllowed(BaseModel):
    edit: bool = Field(description="Its author")
    delete: bool = Field(description="Its author, or a moderator")


class CommentOut(BaseModel):
    id: uuid.UUID
    author: Person | None
    body: str
    created_at: datetime
    edited_at: datetime | None
    allowed: ItemAllowed


class PostAllowed(ItemAllowed):
    pin: bool = Field(description="Pin or unpin it (pinPosts)")


class PostOut(BaseModel):
    id: uuid.UUID
    space_id: uuid.UUID
    module_id: str
    author: Person | None
    title: str
    body: str
    pinned: bool = Field(description="Pinned right now (a pin past its end isn't)")
    pinned_at: datetime | None
    pin_until: datetime | None = Field(description="When the pin ends; empty: until unpinned")
    created_at: datetime
    edited_at: datetime | None
    liked_by: list[uuid.UUID] = Field(description="Who liked it")
    seen: bool = Field(description="You've seen it (authors always have)")
    comments: list[CommentOut]
    allowed: PostAllowed


class BoardAllowed(BaseModel):
    post: bool = Field(description="Post on the Board (postAnnouncements)")
    pin: bool = Field(description="Pin posts (pinPosts)")
    moderate: bool = Field(description="Delete anyone's posts and comments (moderate)")


class BoardOut(BaseModel):
    space_id: uuid.UUID
    module_id: str
    posts: list[PostOut] = Field(description="Pinned first, then newest first")
    unread: int = Field(description="Posts you haven't seen")
    allowed: BoardAllowed
