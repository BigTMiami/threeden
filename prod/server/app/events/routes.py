"""Events: making, reading, changing, deleting (and Undo), and answering (RSVP).

Who may do what is in rules.py; dev_plan_2.md's Cycle 7 note has the table.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from fastapi.responses import JSONResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.sessions import CurrentAuth, MaybeAuth
from app.core.db import get_db
from app.core.ids import uuid7
from app.events import rules
from app.events.models import Event, EventCohost, EventInvitee, EventRsvp
from app.events.schemas import (
    EventChanges,
    EventConflictOut,
    EventCover,
    EventIn,
    EventOut,
    RsvpIn,
    event_out,
    saved_cover,
)
from app.events.visibility import visible_to
from app.files import covers
from app.notifications import notify
from app.spaces.access import refuse, require, role_in, space_for
from app.spaces.models import Membership
from app.spaces.schemas import errors

router = APIRouter(prefix="/api/v1/events", tags=["events"])
in_spaces = APIRouter(prefix="/api/v1/spaces", tags=["events"])

DB = Annotated[Session, Depends(get_db)]

NOT_FOUND = "This event doesn’t exist, or it’s private."
CHANGED = "This event changed since you opened it. Have a look, then answer again."
EDITED = "Someone else changed this event while you were editing."
DELETED = "Someone deleted this event while you were editing."
FULL = "It’s full."
ENTRY = "This is a calendar entry, not an event, so it doesn’t take RSVPs."
CANT_EDIT = "Only its hosts and the group’s admins can change this event."
CANT_CREATE = "Only some members can add events to this group’s calendar."
ENDS_FIRST = "It ends before it starts."
TAKEN = "There’s already an event with that id."
NO_COVER_PHOTO = "That cover photo isn’t there. Upload it again."


def _visible_event(
    db: Session,
    event_id: uuid.UUID,
    account_id: uuid.UUID | None,
    *,
    lock: bool = False,
    include_deleted: bool = False,
) -> Event:
    """The event, if this person may see it; 404 otherwise (whether or not it exists)."""
    query = select(Event).where(
        Event.id == event_id, visible_to(account_id, include_deleted=include_deleted)
    )
    if lock:
        # Changes and answers to one event take turns, so two people can't
        # both take its last spot, or both save over the same version.
        query = query.with_for_update(of=Event).execution_options(populate_existing=True)
    event = db.scalar(query)
    if event is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return event


def _out(db: Session, event: Event, account_id: uuid.UUID | None) -> EventOut:
    role = role_in(db, event.space_id, account_id)
    return event_out(event, account_id, rules.allowed(event, account_id, role))


def _reloaded(db: Session, event_id: uuid.UUID, account_id: uuid.UUID) -> EventOut:
    db.expire_all()
    return _out(db, _visible_event(db, event_id, account_id, include_deleted=True), account_id)


def _editable_event(db: Session, event_id: uuid.UUID, me: uuid.UUID) -> Event:
    """The event (deleted or not, locked) if you may change it: 404 if you
    can't see it, 403 if you can see it but not change it. A deleted event
    you couldn't change is 404, as if it were gone."""
    event = _visible_event(db, event_id, me, lock=True, include_deleted=True)
    if not rules.can_edit(event, me, role_in(db, event.space_id, me)):
        if event.deleted_at is not None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
        raise refuse(CANT_EDIT)
    return event


def _members(db: Session, space_id: uuid.UUID, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    found = set(
        db.scalars(
            select(Membership.account_id).where(
                Membership.space_id == space_id, Membership.account_id.in_(ids)
            )
        )
    )
    if found != set(ids):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Co-hosts must be in the group.")
    return found


def _accounts(db: Session, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    found = set(db.scalars(select(Account.id).where(Account.id.in_(ids))))
    if found != set(ids):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail="Someone you invited doesn’t have an account."
        )
    return found


def _time_of(event: Event) -> tuple:
    """What "when" means for notifications: a change here tells those coming."""
    return (event.starts_at, event.ends_at, event.all_day, event.time_zone)


def _set(event: Event, field: str, value: object) -> bool:
    """Set a field if it's different. True if it changed."""
    if getattr(event, field) == value:
        return False
    setattr(event, field, value)
    return True


def _set_cohosts(db: Session, event: Event, ids: list[uuid.UUID]) -> bool:
    wanted = _members(db, event.space_id, ids) - {event.created_by}
    current = {c.account_id for c in event.cohosts}
    if wanted == current:
        return False
    event.cohosts[:] = [c for c in event.cohosts if c.account_id in wanted] + [
        EventCohost(account_id=a) for a in sorted(wanted - current)
    ]
    return True


def _set_invitees(db: Session, event: Event, ids: list[uuid.UUID]) -> bool:
    wanted = _accounts(db, ids)
    current = {i.account_id for i in event.invitees}
    if wanted == current:
        return False
    event.invitees[:] = [i for i in event.invitees if i.account_id in wanted] + [
        EventInvitee(account_id=a) for a in sorted(wanted - current)
    ]
    return True


def _set_cover(db: Session, event: Event, cover: EventCover) -> bool:
    """Give the event this cover. Its photos are finished cover uploads of
    the event's group. A photo it no longer uses is deleted. True if the
    cover changed."""
    after = cover.saved()
    before = saved_cover(event.cover)
    if after == before:
        return False
    for field in covers.FILE_FIELDS:
        file_id = after.get(field)
        if file_id and not covers.ready(db, event.space_id, uuid.UUID(file_id)):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NO_COVER_PHOTO)
    covers.drop_replaced(db, before, after)
    event.cover = after
    return True


def _settle(event: Event) -> bool:
    """Make the event's fields agree: entries are group items with no limit,
    all-day items run midnight to midnight, and it can't end before it starts.
    True if that changed anything."""
    changed = False
    if event.kind == "entry":
        changed |= _set(event, "visibility", "group")
        changed |= _set(event, "capacity", None)
    if event.all_day:
        starts_at, ends_at = rules.all_day_bounds(event.starts_at, event.ends_at, event.time_zone)
        changed |= _set(event, "starts_at", starts_at)
        changed |= _set(event, "ends_at", ends_at)
    if event.ends_at is not None and event.ends_at < event.starts_at:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=ENDS_FIRST)
    return changed


# ─── Making one ──────────────────────────────────────────────────────────────


@in_spaces.post(
    "/{space_id}/events",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409),
)
def create_event(space_id: uuid.UUID, body: EventIn, auth: CurrentAuth, db: DB) -> EventOut:
    """Add an event or a calendar entry to a group's calendar (`createEvents`).
    You're its host."""
    me = auth.account.id
    space, role = space_for(db, space_id, me)
    require(rules.can_create(space, role), CANT_CREATE)
    if body.id is not None and (existing := db.get(Event, body.id)) is not None:
        if existing.space_id != space.id or existing.created_by != me:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return _reloaded(db, existing.id, me)  # sent twice: the one it made the first time
    event = Event(
        id=body.id or uuid7(),
        space_id=space.id,
        kind=body.kind,
        title=body.title,
        starts_at=body.starts_at,
        ends_at=body.ends_at,
        all_day=body.all_day,
        time_zone=body.time_zone,
        location=body.location.strip(),
        notes=body.notes,
        color=body.color,
        visibility=body.visibility,
        capacity=body.capacity,
        created_by=me,
        updated_by=me,
    )
    event.space = space
    _settle(event)
    _set_cover(db, event, body.cover)
    db.add(event)
    db.flush()
    _set_cohosts(db, event, body.cohosts)
    _set_invitees(db, event, body.invitees)
    notify.event_added(db, event, auth.account)
    notify.event_invited(db, event, auth.account, {i.account_id for i in event.invitees})
    notify.cohost_added(db, event, auth.account, {c.account_id for c in event.cohosts})
    db.commit()
    return _reloaded(db, event.id, me)


# ─── Reading one ─────────────────────────────────────────────────────────────


@router.get("/{event_id}", responses=errors(404))
def read_event(event_id: uuid.UUID, auth: MaybeAuth, db: DB) -> EventOut:
    """One event: details, hosts, counts, your answer, who answered, and what
    you may do with it.

    Public events are open to everyone, even someone not signed in.
    """
    account_id = auth.account.id if auth else None
    return _out(db, _visible_event(db, event_id, account_id), account_id)


# ─── Changing, deleting, Undo ────────────────────────────────────────────────

EDITABLE = (
    "kind",
    "title",
    "starts_at",
    "ends_at",
    "all_day",
    "time_zone",
    "location",
    "notes",
    "color",
    "visibility",
    "capacity",
)
REQUIRED = {"kind", "title", "starts_at", "all_day", "time_zone", "location", "notes", "color"}


@router.patch(
    "/{event_id}",
    responses={**errors(400, 401, 403, 404), 409: {"model": EventConflictOut}},
)
def update_event(event_id: uuid.UUID, body: EventChanges, auth: CurrentAuth, db: DB) -> EventOut:
    """Change some of an event's fields: send only those, and the `version`
    you started from.

    409 if it changed (or was deleted) since then, with the event as it is
    now: compare, then send your changes again with its `version`.
    """
    me = auth.account.id
    event = _editable_event(db, event_id, me)
    if event.deleted_at is not None or body.version != event.version:
        conflict = EventConflictOut(
            detail=DELETED if event.deleted_at else EDITED, event=_out(db, event, me)
        )
        return JSONResponse(  # type: ignore[return-value]
            conflict.model_dump(mode="json"), status_code=status.HTTP_409_CONFLICT
        )

    sent = body.model_dump(exclude_unset=True)
    sent.update(dict.fromkeys(body.clear))
    time_before = _time_of(event)
    place_before = event.location
    cohosts_before = {c.account_id for c in event.cohosts}
    invitees_before = {i.account_id for i in event.invitees}
    changed = False
    for field in EDITABLE:
        if field not in sent:
            continue
        value = sent[field]
        if value is None and field in REQUIRED:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=f"`{field}` can’t be empty.")
        if field == "location":
            value = value.strip()
        changed |= _set(event, field, value)
    changed |= _settle(event)
    if body.cohosts is not None:
        changed |= _set_cohosts(db, event, body.cohosts)
    if body.invitees is not None:
        changed |= _set_invitees(db, event, body.invitees)
    if body.cover is not None:
        changed |= _set_cover(db, event, body.cover)
    promoted = rules.promote_waitlist(event)  # a higher capacity (or none) lets people in

    if changed:
        event.version += 1
        event.updated_by = me
    actor = auth.account
    new_cohosts = {c.account_id for c in event.cohosts} - cohosts_before
    notify.cohost_added(db, event, actor, new_cohosts)
    notify.event_invited(db, event, actor, {i.account_id for i in event.invitees} - invitees_before)
    notify.event_changed(
        db, event, actor, time=_time_of(event) != time_before, place=event.location != place_before
    )
    notify.waitlist_promoted(db, event, promoted, actor)
    db.commit()
    return _reloaded(db, event.id, me)


@router.delete(
    "/{event_id}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(401, 403, 404)
)
def delete_event(event_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Delete an event: it's gone for everyone. `POST …/restore` brings it back (Undo)."""
    me = auth.account.id
    event = _editable_event(db, event_id, me)
    if event.deleted_at is None:
        event.deleted_at = datetime.now(UTC)
        event.updated_by = me
        event.version += 1
        notify.event_cancelled(db, event, auth.account)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{event_id}/restore", responses=errors(401, 403, 404))
def restore_event(event_id: uuid.UUID, auth: CurrentAuth, db: DB) -> EventOut:
    """Undo a delete (or put back an event someone else deleted). Returns it."""
    me = auth.account.id
    event = _editable_event(db, event_id, me)
    if event.deleted_at is not None:
        notify.event_restored(db, event, event.deleted_at)
        event.deleted_at = None
        event.updated_by = me
        event.version += 1
        db.commit()
    return _reloaded(db, event.id, me)


# ─── Answering ───────────────────────────────────────────────────────────────


@router.put("/{event_id}/rsvp", responses=errors(400, 401, 404, 409))
def answer_event(event_id: uuid.UUID, body: RsvpIn, auth: CurrentAuth, db: DB) -> EventOut:
    """Going, Maybe, Can't go, or the waitlist (`null` takes your answer back).
    Returns the event.

    Going when it's full is refused (409); join the waitlist instead, and the
    first in line moves up when a spot opens. Asking for the waitlist when
    there's room makes you Going. 409 also if `version` is out of date (the
    event changed since you looked); 400 for a calendar entry.
    """
    me = auth.account.id
    event = _visible_event(db, event_id, me, lock=True)
    if event.kind != "event":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=ENTRY)
    if body.version is not None and body.version != event.version:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=CHANGED)

    mine = next((r for r in event.rsvps if r.account_id == me), None)
    before = mine.answer if mine else None
    was_going = before == "going"
    answer = body.answer.value if body.answer else None
    if not was_going:
        if answer == "going" and not rules.has_room(event):
            raise HTTPException(status.HTTP_409_CONFLICT, detail=FULL)
        if answer == "waitlist" and rules.has_room(event):
            answer = "going"
    elif answer == "waitlist":
        answer = "going"  # already has a spot: keeps it

    if answer is None:
        if mine is not None:
            event.rsvps.remove(mine)
    elif mine is None:
        event.rsvps.append(EventRsvp(account_id=me, answer=answer))
    elif mine.answer != answer:
        mine.answer = answer
        mine.answered_at = func.now()  # type: ignore[assignment]
    if answer is not None and answer != before:
        notify.answered(db, event, auth.account, answer)
    if was_going and answer != "going":
        db.flush()
        notify.waitlist_promoted(db, event, rules.promote_waitlist(event), auth.account)
    db.commit()
    db.expire_all()
    return _out(db, _visible_event(db, event_id, me), me)
