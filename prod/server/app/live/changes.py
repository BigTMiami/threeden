"""Noticing changes, and telling the API processes who should hear about them.

Every database session is watched (SQLAlchemy's session events):

1. After each flush, the rows that were added, changed or deleted are noted:
   an event (or its answers, hosts or guests), a group (or its members or
   join requests), a notification, or a sign-in that was signed out.
2. Just before the commit, those notes become messages, each with the
   people who should get it, sent as a Postgres NOTIFY on the "live"
   channel. NOTIFY is part of the transaction: it goes out only if the
   change is saved.
3. Every API process listens on "live" (hub.py) and passes each message to
   the connections it holds for those people.

The messages say what changed, never the details (docs/dev_plan_notifications.md,
Cycle 10's design note):

    {"t": "event", "event": "<id>", "space": "<id>"}
    {"t": "space", "space": "<id>"}
    {"t": "bell"}
    {"t": "tasks", "list": "<id>", "space": "<id>" or null}   (Cycle 11)
    {"t": "page", "space": "<id>"}      (Cycle 12: its tabs, modules, cover or a Document)
    {"t": "board", "space": "<id>", "module": "<id>"}   (Cycle 13: a post, comment or like)
    {"t": "forum", "space": "<id>", "module": "<id>"}   (Cycle 13: a thread or reply)
    {"t": "files", "space": "<id>", "module": "<id>"}   (Cycle 15: a file or folder)
    {"t": "chat", "conversation": "<id>"}   (Cycle 14: a message, an edit, a reaction,
                                        a rename or someone leaving; your own "read")
    {"t": "chats"}                      (Cycle 14: you blocked or unblocked someone)
    {"t": "bye", "session": "<id>"}     (only to the hub: it closes those connections)
"""

import json
import uuid

from sqlalchemy import event as sa_event
from sqlalchemy import exists, select, text, union
from sqlalchemy.orm import Session

from app.auth.models import AuthSession
from app.board.models import BoardComment, BoardLike, BoardPost
from app.chat.models import Block, Conversation, ConversationMember, Message, MessageReaction
from app.chat.people import people_in
from app.events.models import Event, EventCohost, EventInvitee, EventRsvp
from app.events.visibility import visible_to
from app.files.models import Folder, StoredFile
from app.forum.models import ForumReply, ForumThread
from app.notifications.models import Notification
from app.pages.models import Page, PageModule
from app.spaces.models import JoinRequest, Membership, Space, SpaceInvitation
from app.tasks.models import Task, TaskAssignee, TaskList

CHANNEL = "live"
# Postgres caps a NOTIFY at 8000 bytes; this many people's ids fit easily.
PER_NOTIFY = 100

Key = tuple[str, ...]


def _keys(obj: object) -> list[Key]:
    """What this changed row is about."""
    match obj:
        case Event():
            return [("event", str(obj.id))]
        case EventRsvp() | EventCohost() | EventInvitee():
            return [("event", str(obj.event_id))]
        case Notification():
            return [("bell", str(obj.account_id))]
        case Membership() | JoinRequest() | SpaceInvitation():
            return [("space", str(obj.space_id), str(obj.account_id))]
        case Space():
            return [("space", str(obj.id), "")]
        case AuthSession() if obj.revoked_at is not None:
            return [("bye", str(obj.account_id), str(obj.id))]
        case TaskList():
            # Who sees it, noted now: a deleted list can't be looked up later.
            return [("tasks", str(obj.id), str(obj.space_id or ""), str(obj.owner_id or ""))]
        case Task():
            return [("tasks", str(obj.list_id), "", "")]
        case TaskAssignee():
            return [("task", str(obj.task_id))]
        case Page() | PageModule():
            return [("page", str(obj.space_id))]
        case BoardPost() | ForumThread():
            kind = "board" if isinstance(obj, BoardPost) else "forum"
            return [(kind, str(obj.space_id), obj.module_id)]
        case Folder() | StoredFile() if obj.module_id:
            return [("files", str(obj.space_id), obj.module_id)]
        case BoardComment() | BoardLike():
            return [("boardpost", str(obj.post_id))]
        case ForumReply():
            return [("forumthread", str(obj.thread_id))]
        case Conversation():
            return [("chat", str(obj.id))]
        case Message():
            return [("chat", str(obj.conversation_id))]
        case MessageReaction():
            return [("chatmessage", str(obj.message_id))]
        case ConversationMember():
            # How far someone has read (or that they left): theirs alone.
            return [("chatread", str(obj.conversation_id), str(obj.account_id))]
        case Block():
            return [("chats", str(obj.account_id))]
    # Who has seen what (BoardSeen, ForumSeen) and following matter only to
    # that person, whose app already knows: no message.
    return []


def note_bell(session: Session, account_id: uuid.UUID) -> None:
    """For changes made in bulk (UPDATE … WHERE), which the session can't see
    row by row: this person's bell changed."""
    session.info.setdefault("live", set()).add(("bell", str(account_id)))


@sa_event.listens_for(Session, "after_flush")
def _note(session: Session, _context) -> None:
    noted: set[Key] = session.info.setdefault("live", set())
    for obj in [*session.new, *session.deleted]:
        noted.update(_keys(obj))
    for obj in session.dirty:
        if session.is_modified(obj, include_collections=False):
            noted.update(_keys(obj))


@sa_event.listens_for(Session, "before_commit")
def _send(session: Session) -> None:
    session.flush()  # the last changes get noted too
    noted: set[Key] = session.info.pop("live", set())
    if noted:
        for people, message in messages(session, noted):
            notify(session, people, message)


@sa_event.listens_for(Session, "after_rollback")
def _forget(session: Session) -> None:
    session.info.pop("live", None)


def messages(db: Session, noted: set[Key]) -> list[tuple[list[str], dict]]:
    """Each message, and who gets it."""
    out: list[tuple[list[str], dict]] = []
    spaces: dict[str, set[str]] = {}
    lists: dict[str, tuple[str, str]] = {}  # list id: (group, owner), if known
    boards: set[Key] = set()  # (board, forum or files; group; module)
    chats: set[str] = set()  # conversations
    reads: set[tuple[str, str]] = set()  # (conversation, person)
    for key in sorted(noted):
        kind = key[0]
        if kind == "task":
            task = db.get(Task, uuid.UUID(key[1]))
            if task is not None:
                lists.setdefault(str(task.list_id), ("", ""))
        elif kind == "tasks":
            known = lists.get(key[1], ("", ""))
            lists[key[1]] = (key[2] or known[0], key[3] or known[1])
        if kind == "event":
            event = db.get(Event, uuid.UUID(key[1]))
            if event is not None:
                message = {"t": "event", "event": key[1], "space": str(event.space_id)}
                out.append((can_see(db, event), message))
        elif kind == "bell":
            out.append(([key[1]], {"t": "bell"}))
        elif kind == "space":
            affected = spaces.setdefault(key[1], set())
            if key[2]:
                affected.add(key[2])
        elif kind == "bye":
            out.append(([key[1]], {"t": "bye", "session": key[2]}))
        elif kind == "page":
            out.append((sorted(members(db, key[1])), {"t": "page", "space": key[1]}))
        elif kind in ("boardpost", "forumthread"):
            parent = db.get(BoardPost if kind == "boardpost" else ForumThread, uuid.UUID(key[1]))
            if parent is not None:
                boards.add(
                    (
                        "board" if kind == "boardpost" else "forum",
                        str(parent.space_id),
                        parent.module_id,
                    )
                )
        elif kind in ("board", "forum", "files"):
            boards.add(key)
        elif kind == "chat":
            chats.add(key[1])
        elif kind == "chatmessage":
            message = db.get(Message, uuid.UUID(key[1]))
            if message is not None:
                chats.add(str(message.conversation_id))
        elif kind == "chatread":
            reads.add((key[1], key[2]))
        elif kind == "chats":
            out.append(([key[1]], {"t": "chats"}))
    told: set[tuple[str, str]] = set()
    for conversation_id in sorted(chats):
        conversation = db.get(Conversation, uuid.UUID(conversation_id))
        if conversation is not None:
            people = sorted(str(p) for p in people_in(db, conversation))
            told.update((conversation_id, p) for p in people)
            out.append((people, {"t": "chat", "conversation": conversation_id}))
    for conversation_id, person in sorted(reads - told):
        out.append(([person], {"t": "chat", "conversation": conversation_id}))
    for what, space_id, module_id in sorted(boards):
        message = {"t": what, "space": space_id, "module": module_id}
        out.append((sorted(members(db, space_id)), message))
    for space_id, affected in spaces.items():
        out.append((sorted(members(db, space_id) | affected), {"t": "space", "space": space_id}))
    for list_id, (space_id, owner_id) in lists.items():
        if not (space_id or owner_id):
            task_list = db.get(TaskList, uuid.UUID(list_id))
            if task_list is None:
                continue
            space_id, owner_id = str(task_list.space_id or ""), str(task_list.owner_id or "")
        people = sorted(members(db, space_id)) if space_id else [owner_id]
        out.append((people, {"t": "tasks", "list": list_id, "space": space_id or None}))
    return [(people, message) for people, message in out if people]


def can_see(db: Session, event: Event) -> list[str]:
    """Who can see this event (deleted or not), among its group's members and
    the people tied to it. Each is checked with the API's own rule
    (visibility.py): a few dozen small queries for a group, which is fine."""
    tied = db.scalars(
        union(
            select(Membership.account_id).where(Membership.space_id == event.space_id),
            select(EventRsvp.account_id).where(EventRsvp.event_id == event.id),
            select(EventInvitee.account_id).where(EventInvitee.event_id == event.id),
            select(EventCohost.account_id).where(EventCohost.event_id == event.id),
        )
    ).all()
    candidates = set(tied) | ({event.created_by} if event.created_by else set())
    return sorted(
        str(person)
        for person in candidates
        if db.scalar(
            select(exists().where(Event.id == event.id, visible_to(person, include_deleted=True)))
        )
    )


def members(db: Session, space_id: str) -> set[str]:
    found = db.scalars(
        select(Membership.account_id).where(Membership.space_id == uuid.UUID(space_id))
    )
    return {str(account_id) for account_id in found}


def notify(db: Session, people: list[str], message: dict) -> None:
    for start in range(0, len(people), PER_NOTIFY):
        payload = json.dumps({"to": people[start : start + PER_NOTIFY], "m": message})
        db.execute(
            text("SELECT pg_notify(:channel, :payload)"), {"channel": CHANNEL, "payload": payload}
        )
