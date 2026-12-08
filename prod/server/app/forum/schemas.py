"""What the Forum endpoints take and give back (Cycle 13)."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator

from app.board.schemas import MAX_TEXT, ItemAllowed
from app.spaces.schemas import Person

DEFAULT_TAGS = ["General", "Questions", "Ideas", "Meetings"]


def _trim(value: str) -> str:
    return value.strip()


class Who(StrEnum):
    everyone = "everyone"
    admins = "admins"


class ForumSettings(BaseModel):
    """A Forum's settings, changed by moderators."""

    tags: list[str] = Field(default_factory=lambda: list(DEFAULT_TAGS), max_length=12)
    who_can_start: Who = Field(default=Who.everyone, description="Who can start threads")
    who_can_reply: Who = Field(default=Who.everyone, description="Who can reply")
    notify_new_threads: bool = Field(
        default=False, description="Tell every member about each new thread"
    )
    guidelines: str = Field(default="", max_length=2000, description="Shown above the threads")

    @field_validator("tags")
    @classmethod
    def _tags(cls, tags: list[str]) -> list[str]:
        cleaned: list[str] = []
        for tag in tags:
            tag = " ".join(tag.split())[:40]
            if tag and tag not in cleaned:
                cleaned.append(tag)
        return cleaned


class ThreadIn(BaseModel):
    id: uuid.UUID | None = Field(default=None, description="Made by the app")
    title: str = Field(min_length=1, max_length=200)
    body: str = Field(default="", max_length=MAX_TEXT)
    tag: str = Field(default="", max_length=40)

    _trim = field_validator("title", "body", "tag")(_trim)


class ThreadChanges(BaseModel):
    """Only what changes. Its author changes the words; pinPosts pins;
    moderate locks."""

    title: str | None = Field(default=None, min_length=1, max_length=200)
    body: str | None = Field(default=None, max_length=MAX_TEXT)
    tag: str | None = Field(default=None, max_length=40)
    pinned: bool | None = None
    locked: bool | None = None


class FollowIn(BaseModel):
    follow: bool


class ReplyIn(BaseModel):
    id: uuid.UUID | None = Field(default=None, description="Made by the app")
    body: str = Field(min_length=1, max_length=MAX_TEXT)
    parent_id: uuid.UUID | None = Field(default=None, description="The reply this answers")

    _trim = field_validator("body")(_trim)


class ReplyChanges(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_TEXT)


class ReplyOut(BaseModel):
    id: uuid.UUID
    parent_id: uuid.UUID | None
    author: Person | None = Field(description="Empty once deleted")
    body: str = Field(description="Empty once deleted")
    deleted: bool = Field(description="Kept as “[deleted]”, because others answered it")
    created_at: datetime
    edited_at: datetime | None
    allowed: ItemAllowed


class ThreadAllowed(ItemAllowed):
    reply: bool = Field(description="Reply (the Forum's setting; not once locked)")
    pin: bool = Field(description="Pin it (pinPosts)")
    lock: bool = Field(description="Lock it (moderate)")


class ThreadOut(BaseModel):
    id: uuid.UUID
    space_id: uuid.UUID
    module_id: str
    author: Person | None
    title: str
    body: str
    tag: str
    pinned: bool
    locked: bool
    created_at: datetime
    edited_at: datetime | None
    last_reply_at: datetime | None
    following: bool = Field(description="You hear about its replies")
    seen_at: datetime | None = Field(description="When you last opened it")
    new_replies: int = Field(description="Replies from others since you last opened it")
    replies: list[ReplyOut] = Field(description="Oldest first; nest them by parent_id")
    allowed: ThreadAllowed


class ForumAllowed(BaseModel):
    start: bool = Field(description="Start a thread (the Forum's setting)")
    moderate: bool = Field(description="Change settings, lock, delete anyone's (moderate)")
    pin: bool = Field(description="Pin threads (pinPosts)")


class ForumOut(BaseModel):
    space_id: uuid.UUID
    module_id: str
    settings: ForumSettings
    threads: list[ThreadOut] = Field(description="Pinned first, then the most recently active")
    allowed: ForumAllowed
