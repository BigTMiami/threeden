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

import re
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy import text as sql
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.models import AuthSession
from app.chat import people as chat_people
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


def group_invited(db: Session, space: Space, actor: Account, account_id: uuid.UUID) -> None:
    """A member invited you to a group (Cycle 17). It needs you: emailed
    and pushed, as your settings allow, even if you've never been in it."""
    _make(
        db,
        {account_id},
        kind="group_invited",
        actor=actor,
        space=space,
        text=f"{actor.name} invited you to {space.name}",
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


# ─── Board and Forum (Cycle 13) ──────────────────────────────────────────────

MENTION = re.compile(r"(?<![\w@])@([a-z0-9_.]{3,20})", re.I)


def _members(db: Session, space_id: uuid.UUID, *, unmuted: bool = False) -> set[uuid.UUID]:
    query = select(Membership.account_id).where(Membership.space_id == space_id)
    if unmuted:
        query = query.where(Membership.muted.is_(False))
    return set(db.scalars(query))


def _mentioned(db: Session, space_id: uuid.UUID, text: str) -> set[uuid.UUID]:
    """The group's members named with @username in the text."""
    names = {name.lower() for name in MENTION.findall(text)}
    if not names:
        return set()
    return set(
        db.scalars(
            select(Account.id)
            .join(Membership, Membership.account_id == Account.id)
            .where(Membership.space_id == space_id, func.lower(Account.username).in_(names))
        )
    )


def _name(title: str, body: str) -> str:
    """What to call a post or thread in a sentence: its title, else its first words."""
    text = " ".join((title or body).split())
    return quoted(text if len(text) <= 50 else f"{text[:49]}…")


def mentions(
    db: Session, space: Space, text: str, actor: Account, where: str, data: dict[str, Any]
) -> set[uuid.UUID]:
    """Tell the people @mentioned. Returns who, so they aren't told twice."""
    people = _mentioned(db, space.id, text) - {actor.id}
    _make(
        db,
        set(people),
        kind="mentioned",
        actor=actor,
        space=space,
        data=data,
        text=f"{actor.name} mentioned you in {where} ({space.name})",
    )
    return people


def board_posted(db: Session, post: Any, space: Space, actor: Account) -> None:
    """A new Board post: the group, except anyone who muted it (bell only).
    Anyone @mentioned hears that instead."""
    name = _name(post.title, post.body)
    data = {"module_id": post.module_id, "post_id": str(post.id)}
    told = mentions(db, space, f"{post.title} {post.body}", actor, name, data)
    _make(
        db,
        _members(db, space.id, unmuted=True) - told,
        kind="board_post",
        actor=actor,
        space=space,
        data=data,
        text=f"{actor.name} posted {name} on the Board in {space.name}",
        needs_you=False,
    )


def board_commented(db: Session, post: Any, comment: Any, space: Space, actor: Account) -> None:
    """A comment: the post's author (needs you), then earlier commenters
    ("also commented", bell only). Anyone @mentioned hears that instead."""
    name = _name(post.title, post.body)
    data = {"module_id": post.module_id, "post_id": str(post.id)}
    told = mentions(db, space, comment.body, actor, f"a comment on {name}", data)
    members = _members(db, space.id)
    author = {post.author_id} & members - told
    _make(
        db,
        set(author),
        kind="board_comment",
        actor=actor,
        space=space,
        data=data,
        text=f"{actor.name} commented on your post {name}",
    )
    earlier = {c.author_id for c in post.comments if c.id != comment.id} & members
    _make(
        db,
        earlier - told - author,
        kind="board_also_commented",
        actor=actor,
        space=space,
        data=data,
        text=f"{actor.name} also commented on {name}",
        needs_you=False,
    )


def forum_thread_started(
    db: Session, thread: Any, space: Space, actor: Account, everyone: bool
) -> None:
    """A new thread: anyone @mentioned; the group too, if the Forum says so."""
    name = _name(thread.title, thread.body)
    data = {"module_id": thread.module_id, "thread_id": str(thread.id)}
    told = mentions(db, space, f"{thread.title} {thread.body}", actor, name, data)
    if everyone:
        _make(
            db,
            _members(db, space.id, unmuted=True) - told,
            kind="forum_thread",
            actor=actor,
            space=space,
            data=data,
            text=f"{actor.name} started {name} in the Forum in {space.name}",
            needs_you=False,
        )


def forum_replied(
    db: Session, thread: Any, reply: Any, followers: set[uuid.UUID], space: Space, actor: Account
) -> None:
    """A reply: the thread's followers (bell only). Anyone @mentioned hears that instead."""
    name = _name(thread.title, thread.body)
    data = {"module_id": thread.module_id, "thread_id": str(thread.id)}
    told = mentions(db, space, reply.body, actor, f"a reply in {name}", data)
    _make(
        db,
        followers & _members(db, space.id) - told,
        kind="forum_reply",
        actor=actor,
        space=space,
        data=data,
        text=f"{actor.name} replied in {name}",
        needs_you=False,
    )


# ─── Messages (Cycle 14) ─────────────────────────────────────────────────────


def _cut(text: str, length: int = 120) -> str:
    text = " ".join(text.split())
    return text if len(text) <= length else f"{text[: length - 1]}…"


def message_sent(
    db: Session,
    conversation: Any,
    message: Any,
    actor: Account,
    *,
    people: set[uuid.UUID],
    space: Space | None,
) -> None:
    """A message: a push to everyone else in a direct or small conversation.
    In a group's chat, only the people @mentioned get one (even if they muted
    the group). Never from someone either of you blocked, and not in the bell."""
    words = _cut(message.body)
    if conversation.kind == "group" and space is not None:
        recipients = _mentioned(db, space.id, message.body)
        text = f"{actor.name} in {space.name}’s chat: {words}"
    elif conversation.kind == "small":
        recipients = set(people)
        others = len(people) - 2  # not you, not the sender
        where = conversation.name or (
            "you and 1 other" if others == 1 else f"you and {others} others"
        )
        text = (
            f"{actor.name} in {where}: {words}"
            if conversation.name
            else f"{actor.name} (to {where}): {words}"
        )
    else:
        recipients = set(people)
        text = f"{actor.name}: {words}"
    recipients -= {actor.id} | chat_people.blocked_with(db, actor.id)
    _push_only(
        db,
        recipients,
        kind="message",
        actor=actor,
        space=space,
        text=text,
        data={"conversation_id": str(conversation.id)},
    )


def _push_only(
    db: Session,
    recipients: set[uuid.UUID],
    *,
    kind: str,
    actor: Account,
    space: Space | None,
    text: str,
    data: dict[str, Any],
) -> None:
    """A push and nothing else: a row the bell leaves out (bell.NOT_IN_BELL),
    already read, with a push job. Only for people with a phone who have
    message pushes on."""
    if not recipients:
        return
    settings = dict(
        db.execute(
            select(Account.id, Account.notification_settings).where(Account.id.in_(recipients))
        ).all()
    )
    wanted = {a for a in recipients if settings_of(settings.get(a)).messages == "on"}
    with_phones = set(
        db.scalars(
            select(AuthSession.account_id)
            .join(Device, Device.session_id == AuthSession.id)
            .where(
                AuthSession.account_id.in_(wanted),
                AuthSession.revoked_at.is_(None),
                AuthSession.expires_at > datetime.now(UTC),
            )
        )
    )
    now = datetime.now(UTC)
    for account_id in sorted(with_phones):
        notification = Notification(
            account_id=account_id,
            kind=kind,
            actor_id=actor.id,
            space_id=space.id if space else None,
            text=text[:500],
            data={**({"space_name": space.name} if space else {}), **data},
            needs_you=True,
            read_at=now,
        )
        db.add(notification)
        db.add(Job(kind="push", notification=notification))
    if with_phones:
        db.execute(sql(WAKE_WORKER))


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
