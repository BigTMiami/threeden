"""Who may make and change events, the waitlist, and all-day times (Cycle 7).

The prototype's rules (web/js/state/events.js canEditEvent), with a
`createEvents` permission (dev_plan_2.md's Cycle 7 note):

    make          members with createEvents (default: everyone)
    edit, delete  the host, co-hosts, anyone with `moderate`, and, for items
                  the whole group sees (visibility 'group', and every entry),
                  anyone with createEvents
"""

import uuid
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func

from app.events.models import Event
from app.events.schemas import EventAllowed
from app.spaces.access import can
from app.spaces.models import Space


def can_create(space: Space, role: str | None) -> bool:
    return can(space, role, "createEvents")


def can_edit(event: Event, account_id: uuid.UUID | None, role: str | None) -> bool:
    if account_id is None:
        return False
    if event.created_by == account_id or any(c.account_id == account_id for c in event.cohosts):
        return True
    if can(event.space, role, "moderate"):
        return True
    whole_group = event.visibility == "group" or event.kind == "entry"
    return whole_group and can_create(event.space, role)


def allowed(event: Event, account_id: uuid.UUID | None, role: str | None) -> EventAllowed:
    edit = can_edit(event, account_id, role)
    return EventAllowed(edit=edit, delete=edit)


def going_count(event: Event) -> int:
    return sum(1 for r in event.rsvps if r.answer == "going")


def has_room(event: Event) -> bool:
    return event.capacity is None or going_count(event) < event.capacity


def promote_waitlist(event: Event) -> list[uuid.UUID]:
    """Move people up from the waitlist, first in line first, while there's
    room. Returns who moved up."""
    promoted = []
    for rsvp in [r for r in event.rsvps if r.answer == "waitlist"]:
        if not has_room(event):
            break
        rsvp.answer = "going"
        rsvp.answered_at = func.now()  # type: ignore[assignment]
        promoted.append(rsvp.account_id)
    return promoted


def all_day_bounds(
    starts_at: datetime, ends_at: datetime | None, time_zone: str
) -> tuple[datetime, datetime]:
    """Midnight on the first day, and the midnight after the last, in `time_zone`.

    An end exactly at midnight is that midnight (the day before is the last
    day); any other end time makes its day the last.
    """
    zone = ZoneInfo(time_zone)
    first = starts_at.astimezone(zone).date()
    if ends_at is None:
        after_last = first + timedelta(days=1)
    else:
        end = ends_at.astimezone(zone)
        after_last = end.date() if end.time() == time(0) else end.date() + timedelta(days=1)
        after_last = max(after_last, first + timedelta(days=1))
    return (
        datetime.combine(first, time(0), zone),
        datetime.combine(after_last, time(0), zone),
    )
