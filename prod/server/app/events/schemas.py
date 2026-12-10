"""What the API sends and receives about events and RSVPs."""

import uuid
from collections import Counter
from datetime import datetime
from enum import StrEnum
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AwareDatetime, BaseModel, Field, field_validator

from app.events.models import Event
from app.spaces.schemas import Person, SpaceBrief


class Answer(StrEnum):
    """`waitlist`: it's full, and you're in line; the first in line moves up to
    Going when a spot opens."""

    going = "going"
    maybe = "maybe"
    no = "no"
    waitlist = "waitlist"


class EventKind(StrEnum):
    """An event has a page and RSVPs; an entry is something to remember, like "Rent due"."""

    event = "event"
    entry = "entry"


class EventVisibility(StrEnum):
    group = "group"
    invite = "invite"
    public = "public"


class EventCoverKind(StrEnum):
    none = "none"
    photo = "photo"


class EventCover(BaseModel):
    """An event's cover photo (Cycle 18), uploaded from
    POST /spaces/{id}/event-covers/uploads, and how it's framed: which part
    shows (`x`, `y`: 0 is the left or top, 100 the right or bottom) and how
    far it's zoomed in (1 just fills the banner)."""

    kind: EventCoverKind = EventCoverKind.none
    file_id: uuid.UUID | None = Field(default=None, description="The photo, when kind is photo")
    small_file_id: uuid.UUID | None = Field(
        default=None, description="A small square cut from the photo (128 px), for lists"
    )
    width: int = Field(default=0, ge=0, le=100_000, description="The photo's size in pixels")
    height: int = Field(default=0, ge=0, le=100_000)
    x: float = Field(default=50, ge=0, le=100)
    y: float = Field(default=50, ge=0, le=100)
    zoom: float = Field(default=1, ge=1, le=3)

    def saved(self) -> dict:
        """As it's kept: no cover keeps nothing else."""
        if self.kind == EventCoverKind.none or self.file_id is None:
            return {"kind": "none"}
        return self.model_dump(mode="json")


def saved_cover(cover: dict | None) -> dict:
    """A cover as it's kept in the database, tidied the same way."""
    return EventCover(**(cover or {})).saved()


class RsvpOut(BaseModel):
    account: Person
    answer: Answer
    answered_at: datetime


class RsvpCounts(BaseModel):
    going: int
    maybe: int
    no: int
    waitlist: int


class EventAllowed(BaseModel):
    """What you may do with this event (the server's checks)."""

    edit: bool = Field(description="Change it, its co-hosts and invitations")
    delete: bool


class EventOut(BaseModel):
    """An event or a calendar entry, as the person asking may see it."""

    id: uuid.UUID
    space: SpaceBrief
    kind: EventKind
    title: str
    starts_at: datetime
    ends_at: datetime | None
    all_day: bool
    time_zone: str = Field(description="Where it happens (IANA name); show its times there")
    location: str
    notes: str
    color: str
    visibility: EventVisibility
    capacity: int | None
    cover: EventCover
    host: Person | None
    cohosts: list[Person]
    version: int = Field(
        description="Send it back with a change or an RSVP; 409 if the event changed since"
    )
    updated_by: Person | None = Field(description="Who last changed (or deleted) it")
    updated_at: datetime
    deleted_at: datetime | None = Field(description="Only set in a 409: it was deleted")
    counts: RsvpCounts
    my_answer: Answer | None
    rsvps: list[RsvpOut] = Field(description="Everyone who answered, earliest first")
    waitlist: list[Person] = Field(description="Who's waiting for a spot, first in line first")
    invitees: list[Person]
    allowed: EventAllowed


class EventConflictOut(BaseModel):
    """409 from a change: the event as it is now (`deleted_at` set if it was
    deleted), so you can compare it with what you started from."""

    detail: str
    event: EventOut


def _time_zone(value: str | None) -> str | None:
    if value is None:
        return None
    try:
        ZoneInfo(value)
    except (ZoneInfoNotFoundError, ValueError):
        raise ValueError(f"“{value}” isn’t a time zone (try America/Chicago).") from None
    return value


def _title(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        raise ValueError("Give it a title.")
    return value


class EventIn(BaseModel):
    """A new event or calendar entry.

    Times carry their offset. For an all-day item, send midnight on its first
    day and midnight after its last (in `time_zone`); the server rounds to
    those midnights. A calendar entry is always seen by the whole group and
    takes no RSVPs.
    """

    id: uuid.UUID | None = Field(
        default=None,
        description="Made by the app, so it can show the event before the server answers "
        "(sending the same one again doesn't make a second event)",
    )
    kind: EventKind = EventKind.event
    title: str = Field(max_length=200)
    starts_at: AwareDatetime
    ends_at: AwareDatetime | None = None
    all_day: bool = False
    time_zone: str = Field(description="IANA name, e.g. America/Chicago")
    location: str = Field(default="", max_length=300)
    notes: str = Field(default="", max_length=10_000)
    color: str = Field(default="blue", max_length=20)
    visibility: EventVisibility = EventVisibility.group
    capacity: int | None = Field(
        default=None, ge=1, le=100_000, description="How many can go; null for no limit"
    )
    cohosts: list[uuid.UUID] = Field(default=[], max_length=200, description="Group members")
    invitees: list[uuid.UUID] = Field(default=[], max_length=200, description="Anyone")
    cover: EventCover = EventCover()

    _check_title = field_validator("title")(_title)
    _check_zone = field_validator("time_zone")(_time_zone)


class EventChanges(BaseModel):
    """Only what you changed, and the `version` you started from (409 with
    the event as it is now, if it changed since). `cohosts` and `invitees`,
    when sent, replace the lists."""

    version: int
    kind: EventKind | None = None
    title: str | None = Field(default=None, max_length=200)
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    all_day: bool | None = None
    time_zone: str | None = None
    location: str | None = Field(default=None, max_length=300)
    notes: str | None = Field(default=None, max_length=10_000)
    color: str | None = Field(default=None, max_length=20)
    visibility: EventVisibility | None = None
    capacity: int | None = Field(default=None, ge=1, le=100_000)
    cohosts: list[uuid.UUID] | None = Field(default=None, max_length=200)
    invitees: list[uuid.UUID] | None = Field(default=None, max_length=200)
    cover: EventCover | None = Field(default=None, description='`{"kind": "none"}` removes it')
    clear: list[Literal["ends_at", "capacity"]] = Field(
        default=[],
        description="Fields to empty (no end time, no limit), for apps that can't send null",
    )

    _check_title = field_validator("title")(_title)
    _check_zone = field_validator("time_zone")(_time_zone)


class RsvpIn(BaseModel):
    answer: Answer | None = Field(
        default=None, description="null (or left out) takes your answer back"
    )
    version: int | None = Field(
        default=None, description="The event's version you were looking at, if you know it"
    )


def event_out(event: Event, account_id: uuid.UUID | None, allowed: EventAllowed) -> EventOut:
    counts = Counter(r.answer for r in event.rsvps)
    mine = next((r.answer for r in event.rsvps if r.account_id == account_id), None)
    return EventOut(
        id=event.id,
        space=SpaceBrief.model_validate(event.space),
        kind=EventKind(event.kind),
        title=event.title,
        starts_at=event.starts_at,
        ends_at=event.ends_at,
        all_day=event.all_day,
        time_zone=event.time_zone,
        location=event.location,
        notes=event.notes,
        color=event.color,
        visibility=EventVisibility(event.visibility),
        capacity=event.capacity,
        cover=EventCover(**event.cover),
        host=Person.model_validate(event.host) if event.host else None,
        cohosts=[Person.model_validate(c.account) for c in event.cohosts],
        version=event.version,
        updated_by=Person.model_validate(event.editor) if event.editor else None,
        updated_at=event.updated_at,
        deleted_at=event.deleted_at,
        counts=RsvpCounts(
            going=counts["going"],
            maybe=counts["maybe"],
            no=counts["no"],
            waitlist=counts["waitlist"],
        ),
        my_answer=Answer(mine) if mine else None,
        rsvps=[
            RsvpOut(
                account=Person.model_validate(r.account),
                answer=Answer(r.answer),
                answered_at=r.answered_at,
            )
            for r in event.rsvps
        ],
        waitlist=[Person.model_validate(r.account) for r in event.rsvps if r.answer == "waitlist"],
        invitees=[Person.model_validate(i.account) for i in event.invitees],
        allowed=allowed,
    )
