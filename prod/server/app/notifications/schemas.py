"""What the API sends and takes about notifications, settings, and iPhones."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field

from app.notifications.bell import Line
from app.notifications.preferences import EmailChoice, PushChoice
from app.spaces.schemas import Person, SpaceBrief


class NotificationKind(StrEnum):
    event_added = "event_added"
    event_invited = "event_invited"
    cohost_added = "cohost_added"
    event_changed = "event_changed"
    event_cancelled = "event_cancelled"
    waitlist_promoted = "waitlist_promoted"
    join_requested = "join_requested"
    join_accepted = "join_accepted"
    rsvp = "rsvp"


class NotificationOut(BaseModel):
    """One line in the bell. Several rows can make one line (the three-day
    rule): `ids` are all of them, to mark read together."""

    id: uuid.UUID = Field(description="The newest row's id")
    ids: list[uuid.UUID]
    kind: NotificationKind
    text: str = Field(examples=["Maya and 3 others are going to “Potluck”"])
    actors: list[Person] = Field(description="Who did it, newest first; up to 3")
    actor_count: int
    space: SpaceBrief | None
    event_id: uuid.UUID | None = Field(description="Open the event's page (#event-<id>)")
    created_at: datetime = Field(description="When the newest row happened")
    read: bool
    needs_you: bool = Field(description="Emailed and pushed; the rest are bell only")


class NotificationPage(BaseModel):
    lines: list[NotificationOut]
    next: datetime | None = Field(
        description="More lines: ask again with `until` set to this. Empty when there are no more"
    )


class UnreadCount(BaseModel):
    count: int = Field(description="Unread lines in the bell (the app's badge)")


class MarkRead(BaseModel):
    ids: list[uuid.UUID] = Field(max_length=500, description="A line's `ids`")


class SettingsChanges(BaseModel):
    """Send only what changes."""

    email: EmailChoice | None = None
    push: PushChoice | None = None


class MuteIn(BaseModel):
    muted: bool


class MuteOut(BaseModel):
    muted: bool


class DeviceIn(BaseModel):
    token: str = Field(
        min_length=16, max_length=200, pattern=r"^[0-9a-fA-F]+$", description="Apple's, as hex"
    )
    environment: str = Field(pattern=r"^(sandbox|production)$")
    app_version: str = Field(default="", max_length=40)


def line_out(line: Line) -> NotificationOut:
    first = line.first
    return NotificationOut(
        id=first.id,
        ids=[r.id for r in line.rows],
        kind=NotificationKind(first.kind),
        text=line.text,
        actors=[Person.model_validate(a) for a in line.actors[:3]],
        actor_count=len(line.actors),
        space=SpaceBrief.model_validate(first.space) if first.space else None,
        event_id=first.event_id,
        created_at=first.created_at,
        read=not line.unread,
        needs_you=first.needs_you,
    )
