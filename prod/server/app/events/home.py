"""Home: what needs you, and what's coming up (Cycle 7.5).

The phone's Home tab, after the web Dashboard's "For you" and "Coming up"
(web/js/modules/dashboard/dashboard-data.js needsYou and myUpcoming):

    to_answer      events in the next `days` you can see and haven't answered,
                   in your groups or invited; not yours to host. Invitations
                   first, then soonest.
    join_requests  people asking to join groups where you manage members
    my_requests    groups you asked to join, still waiting
    coming_up      events and entries in the next `days` that are yours:
                   hosting, co-hosting, going, maybe, on the waitlist, or
                   invited (and not "can't go"); soonest first
    my_tasks, tasks_to_take   tasks (Cycle 11; app/tasks/home.py)

Everything goes through `visible_to`, so Home never lists an event you
couldn't open.
"""

from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import exists, func, or_, select
from sqlalchemy.orm import Session

from app.auth.sessions import CurrentAuth
from app.core.db import get_db
from app.events import rules
from app.events.models import Event, EventCohost, EventInvitee, EventRsvp
from app.events.schemas import EventOut, event_out
from app.events.visibility import visible_to
from app.spaces.access import can
from app.spaces.models import JoinRequest, Membership, Space
from app.spaces.schemas import SpaceBrief, errors
from app.tasks.home import HomeTask, my_tasks, tasks_to_take

router = APIRouter(prefix="/api/v1/me", tags=["events"])

DB = Annotated[Session, Depends(get_db)]

MOST_EVENTS = 200


class JoinRequestsWaiting(BaseModel):
    space: SpaceBrief
    count: int


class HomeOut(BaseModel):
    to_answer: list[EventOut]
    join_requests: list[JoinRequestsWaiting]
    my_requests: list[SpaceBrief]
    coming_up: list[EventOut]
    # Cycle 11; empty from older servers.
    my_tasks: list[HomeTask] = []
    tasks_to_take: list[HomeTask] = []


@router.get("/home", responses=errors(401))
def read_home(
    auth: CurrentAuth,
    db: DB,
    days: Annotated[int, Query(ge=1, le=60, description="How far ahead to look")] = 30,
) -> HomeOut:
    """What needs you, and what's coming up for you, across all your groups."""
    me = auth.account.id
    now = datetime.now(UTC)
    end = now + timedelta(days=days)
    roles = dict(
        db.execute(
            select(Membership.space_id, Membership.role).where(Membership.account_id == me)
        ).all()
    )

    member = exists().where(Membership.space_id == Event.space_id, Membership.account_id == me)
    invited = exists().where(EventInvitee.event_id == Event.id, EventInvitee.account_id == me)
    cohost = exists().where(EventCohost.event_id == Event.id, EventCohost.account_id == me)

    def answered(*answers: str):
        found = exists().where(EventRsvp.event_id == Event.id, EventRsvp.account_id == me)
        return found.where(EventRsvp.answer.in_(answers)) if answers else found

    def events(*conditions, first=()) -> list[EventOut]:
        found = db.scalars(
            select(Event)
            .where(visible_to(me), Event.starts_at < end, *conditions)
            .order_by(*first, Event.starts_at, Event.title)
            .limit(MOST_EVENTS)
        ).all()
        return [event_out(e, me, rules.allowed(e, me, roles.get(e.space_id))) for e in found]

    to_answer = events(
        Event.kind == "event",
        Event.starts_at >= now,
        Event.created_by.is_distinct_from(me),
        ~cohost,
        ~answered(),
        or_(member, invited),
        first=[invited.desc()],  # invitations first
    )

    coming_up = events(
        func.coalesce(Event.ends_at, Event.starts_at) >= now,
        or_(
            Event.created_by == me,
            cohost,
            answered("going", "maybe", "waitlist"),
            invited & ~answered("no"),
        ),
    )

    managed = [
        space
        for space in db.scalars(select(Space).where(Space.id.in_(roles))).all()
        if can(space, roles[space.id], "manageMembers")
    ]
    counts = dict(
        db.execute(
            select(JoinRequest.space_id, func.count())
            .where(JoinRequest.space_id.in_([s.id for s in managed]))
            .group_by(JoinRequest.space_id)
        ).all()
    )
    join_requests = [
        JoinRequestsWaiting(space=SpaceBrief.model_validate(space), count=counts[space.id])
        for space in sorted(managed, key=lambda s: s.name.lower())
        if counts.get(space.id)
    ]
    my_requests = [
        SpaceBrief.model_validate(space)
        for space in db.scalars(
            select(Space)
            .join(JoinRequest, JoinRequest.space_id == Space.id)
            .where(JoinRequest.account_id == me)
            .order_by(JoinRequest.created_at)
        ).all()
    ]
    return HomeOut(
        to_answer=to_answer,
        join_requests=join_requests,
        my_requests=my_requests,
        coming_up=coming_up,
        my_tasks=my_tasks(db, me),
        tasks_to_take=tasks_to_take(db, me),
    )
