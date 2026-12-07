"""Making notifications. The events and groups code calls these just before it
commits, so a notification exists only if the change it's about was saved.

Rules (the design note in docs/dev_plan_notifications.md):

- Nobody hears about their own actions.
- Nobody hears about an event they can't see: every event notification is
  checked with visible_to, the same rule that shows events.
- Muting a group quiets its new events. Things about you (an invitation, a
  change to an event you're going to) still come.
- "Needs you" notifications get an email job and a push job, if the
  person's settings allow it. The rest wait in the bell.
"""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy import text as sql
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.models import AuthSession
from app.events.models import Event
from app.events.visibility import visible_to
from app.live.changes import note_bell
from app.notifications.models import Device, Job, Notification
from app.notifications.preferences import settings_of
from app.notifications.text import ANSWER_WORDS, due_day, quoted, when, when_day
from app.spaces.access import can
from app.spaces.models import Membership, Space
from app.tasks.models import Task

# A deleted event's emails and pushes wait this long, so an Undo right
# after deleting (restore_event) can take them back before anyone hears.
UNDO_GRACE = timedelta(seconds=30)

# Wakes the worker (app/worker.py), which listens on this channel.
WAKE_WORKER = "NOTIFY jobs"


# ─── Events ──────────────────────────────────────────────────────────────────


def event_added(db: Session, event: Event, actor: Account) -> None:
    """A new event: the group's members who can see it, except anyone who
    muted the group. People invited or made co-hosts hear about that instead."""
    if event.kind != "event":
        return  # a plain calendar entry, like "Rent due"
    told_otherwise = {i.account_id for i in event.invitees} | {c.account_id for c in event.cohosts}
    members = db.scalars(
        select(Membership.account_id).where(
            Membership.space_id == event.space_id, Membership.muted.is_(False)
        )
    )
    _make(
        db,
        _who_can_see(db, event, set(members) - told_otherwise),
        kind="event_added",
        actor=actor,
        event=event,
        text=f"{actor.name} added {quoted(event.title)} to {event.space.name} · {when(event)}",
    )


def event_invited(db: Session, event: Event, actor: Account, invited: Iterable[uuid.UUID]) -> None:
    _make(
        db,
        _who_can_see(db, event, set(invited)),
        kind="event_invited",
        actor=actor,
        event=event,
        text=f"{actor.name} invited you to {quoted(event.title)} · {when(event)}",
    )


def cohost_added(db: Session, event: Event, actor: Account, cohosts: Iterable[uuid.UUID]) -> None:
    _make(
        db,
        _who_can_see(db, event, set(cohosts)),
        kind="cohost_added",
        actor=actor,
        event=event,
        text=f"{actor.name} made you a co-host of {quoted(event.title)}",
    )


def event_changed(db: Session, event: Event, actor: Account, *, time: bool, place: bool) -> None:
    """Its time or place changed: everyone going, maybe, or waiting."""
    if not (time or place):
        return
    where = event.location
    if time and place and where:
        what = f"moved {quoted(event.title)} to {when(event)} at {where}"
    elif time:
        what = f"moved {quoted(event.title)} to {when(event)}"
    elif where:
        what = f"changed where {quoted(event.title)} is: {where}"
    else:
        what = f"took the place off {quoted(event.title)}"
    _make(
        db,
        _who_can_see(db, event, _coming(event)),
        kind="event_changed",
        actor=actor,
        event=event,
        text=f"{actor.name} {what}",
    )


def event_cancelled(db: Session, event: Event, actor: Account) -> None:
    """Deleted: everyone going, maybe, or waiting. Delivery waits UNDO_GRACE."""
    _make(
        db,
        _who_can_see(db, event, _coming(event), include_deleted=True),
        kind="event_cancelled",
        actor=actor,
        event=event,
        text=f"{actor.name} cancelled {quoted(event.title)} ({when_day(event)})",
        delay=UNDO_GRACE,
    )


def event_restored(db: Session, event: Event, deleted_at: datetime) -> None:
    """Undo: take back the cancellations made when it was deleted. Emails
    and pushes not yet sent go with them."""
    taken_back = db.scalars(
        delete(Notification)
        .where(
            Notification.event_id == event.id,
            Notification.kind == "event_cancelled",
            Notification.created_at >= deleted_at - timedelta(seconds=1),
        )
        .returning(Notification.account_id)
    )
    for account_id in set(taken_back):
        note_bell(db, account_id)


def waitlist_promoted(
    db: Session, event: Event, promoted: Iterable[uuid.UUID], actor: Account | None = None
) -> None:
    _make(
        db,
        _who_can_see(db, event, set(promoted)),
        kind="waitlist_promoted",
        actor=None,
        skip=actor.id if actor else None,
        event=event,
        text=f"You’re in: a spot opened at {quoted(event.title)} · {when(event)}",
    )


def answered(db: Session, event: Event, actor: Account, answer: str) -> None:
    """Someone answered your event: its host and co-hosts, in the bell only
    (unless they chose "all" for pushes). Grouped by the three-day rule."""
    hosts = {c.account_id for c in event.cohosts}
    if event.created_by:
        hosts.add(event.created_by)
    _make(
        db,
        _who_can_see(db, event, hosts),
        kind="rsvp",
        actor=actor,
        event=event,
        text=f"{actor.name} {ANSWER_WORDS[answer][0]} {quoted(event.title)}",
        data={"answer": answer},
        group_key=f"rsvp:{answer}:{event.id}",
        needs_you=False,
    )


# ─── Groups ──────────────────────────────────────────────────────────────────


def join_requested(db: Session, space: Space, asker: Account) -> None:
    """Someone asks to join: the people who can say yes (manageMembers)."""
    rows = db.execute(
        select(Membership.account_id, Membership.role).where(Membership.space_id == space.id)
    ).all()
    _make(
        db,
        {account_id for account_id, role in rows if can(space, role, "manageMembers")},
        kind="join_requested",
        actor=asker,
        space=space,
        text=f"{asker.name} asked to join {space.name}",
    )


def join_accepted(db: Session, space: Space, actor: Account, account_id: uuid.UUID) -> None:
    _make(
        db,
        {account_id},
        kind="join_accepted",
        actor=actor,
        space=space,
        text=f"You’re in {space.name}",
    )


# ─── Tasks ───────────────────────────────────────────────────────────────────


def _where(task: Task) -> str:
    """ " (14 Juniper Lane)" after a group's task; nothing for your own list."""
    return f" ({task.task_list.space.name})" if task.task_list.space else ""


def _can_see_task(db: Session, task: Task, people: set[uuid.UUID]) -> set[uuid.UUID]:
    """Those of `people` who can see the task's list: the group's members (or
    the list's owner)."""
    if task.task_list.space_id is None:
        return people & {task.task_list.owner_id}  # type: ignore[arg-type]
    return set(
        db.scalars(
            select(Membership.account_id).where(
                Membership.space_id == task.task_list.space_id, Membership.account_id.in_(people)
            )
        )
    )


def task_assigned(db: Session, task: Task, actor: Account, asked: Iterable[uuid.UUID]) -> None:
    """Someone asked you to do a task. You answer with ✓ or ✕."""
    due = f" · due {due_day(task.due)}" if task.due else ""
    _make(
        db,
        _can_see_task(db, task, set(asked)),
        kind="task_assigned",
        actor=actor,
        task=task,
        text=f"{actor.name} asked you to do {quoted(task.text)}{_where(task)}{due}",
    )


def task_declined(db: Session, task: Task, actor: Account, asked_by: uuid.UUID) -> None:
    """Someone said no to a task you asked them to do: you, in the bell."""
    _make(
        db,
        _can_see_task(db, task, {asked_by}),
        kind="task_declined",
        actor=actor,
        task=task,
        text=f"{actor.name} passed on {quoted(task.text)}{_where(task)} and is off it now",
        needs_you=False,
    )


def task_due(db: Session, task: Task, account_id: uuid.UUID, lead: str) -> None:
    """Remind me: the morning it's due, or the evening before."""
    when_due = "today" if lead == "morning" else "tomorrow"
    _make(
        db,
        _can_see_task(db, task, {account_id}),
        kind="task_due",
        actor=None,
        task=task,
        text=f"Reminder: {quoted(task.text)} is due {when_due}{_where(task)}",
    )


# ─── Making the rows ─────────────────────────────────────────────────────────


def _coming(event: Event) -> set[uuid.UUID]:
    return {r.account_id for r in event.rsvps if r.answer in ("going", "maybe", "waitlist")}


def _who_can_see(
    db: Session, event: Event, people: set[uuid.UUID], *, include_deleted: bool = False
) -> set[uuid.UUID]:
    """Those of `people` who can see the event, by the same rule that shows it."""
    db.flush()
    return {
        account_id
        for account_id in people
        if db.scalar(
            select(Event.id).where(
                Event.id == event.id, visible_to(account_id, include_deleted=include_deleted)
            )
        )
        is not None
    }


def _make(
    db: Session,
    recipients: set[uuid.UUID],
    *,
    kind: str,
    actor: Account | None,
    text: str,
    event: Event | None = None,
    task: Task | None = None,
    space: Space | None = None,
    data: dict[str, Any] | None = None,
    group_key: str | None = None,
    needs_you: bool = True,
    delay: timedelta | None = None,
    skip: uuid.UUID | None = None,
) -> None:
    for left_out in (actor.id if actor else None, skip):
        recipients.discard(left_out)  # type: ignore[arg-type]
    if not recipients:
        return
    space = space or (event.space if event else None) or (task.task_list.space if task else None)
    snapshot = {
        **({"space_name": space.name} if space else {}),
        **({"event_title": event.title} if event else {}),
        **({"task_text": task.text, "task_list_id": str(task.list_id)} if task else {}),
        **(data or {}),
    }
    settings = dict(
        db.execute(
            select(Account.id, Account.notification_settings).where(Account.id.in_(recipients))
        ).all()
    )
    with_phones = set(
        db.scalars(
            select(AuthSession.account_id)
            .join(Device, Device.session_id == AuthSession.id)
            .where(
                AuthSession.account_id.in_(recipients),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > datetime.now(UTC),
            )
        )
    )
    run_at = datetime.now(UTC) + delay if delay else None
    jobs = 0
    for account_id in sorted(recipients):
        notification = Notification(
            account_id=account_id,
            kind=kind,
            actor_id=actor.id if actor else None,
            space_id=space.id if space else None,
            event_id=event.id if event else None,
            task_id=task.id if task else None,
            text=text[:500],
            data=snapshot,
            group_key=group_key,
            needs_you=needs_you,
        )
        db.add(notification)
        wants = settings_of(settings.get(account_id))
        kinds = []
        if needs_you and wants.email == "on":
            kinds.append("email")
        if (needs_you or wants.push == "all") and account_id in with_phones:
            kinds.append("push")
        for job_kind in kinds:
            job = Job(kind=job_kind, notification=notification)
            if run_at:
                job.run_at = run_at
            db.add(job)
            jobs += 1
    if jobs:
        # Wakes the worker when this transaction commits (and not if it doesn't).
        db.execute(sql(WAKE_WORKER))
