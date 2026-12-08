"""A group's Forum: threads, replies, following, "new" counts and settings
(Cycle 13).

    GET    /spaces/{id}/forums/{module}             any member
    PUT    /spaces/{id}/forums/{module}/settings    moderate
    POST   /spaces/{id}/forums/{module}/threads     as the Forum's settings say
    PATCH  /forum-threads/{id}                      author (words), pinPosts (pin), moderate (lock)
    DELETE /forum-threads/{id}                      its author, or moderate
    PUT    /forum-threads/{id}/follow               any member
    PUT    /forum-threads/{id}/seen                 any member
    POST   /forum-threads/{id}/replies              as the Forum's settings say; not once locked
    PATCH  /forum-replies/{id}                      its author
    DELETE /forum-replies/{id}                      its author, or moderate

docs/dev_plan_3.md, Cycle 13's design note, has the rest.
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.sessions import CurrentAuth
from app.board.schemas import ItemAllowed
from app.core.db import get_db
from app.core.ids import uuid7
from app.forum.models import ForumFollow, ForumReply, ForumSeen, ForumThread
from app.forum.schemas import (
    FollowIn,
    ForumAllowed,
    ForumOut,
    ForumSettings,
    ReplyChanges,
    ReplyIn,
    ReplyOut,
    ThreadAllowed,
    ThreadChanges,
    ThreadIn,
    ThreadOut,
    Who,
)
from app.notifications import notify
from app.pages.models import PageModule
from app.spaces.access import admin_or_above, can, require, space_for
from app.spaces.models import Space
from app.spaces.schemas import Person, errors

router = APIRouter(prefix="/api/v1", tags=["forum"])

DB = Annotated[Session, Depends(get_db)]

MEMBERS_ONLY = "Only the group’s members can see its Forum."
NO_FORUM = "There’s no Forum with that id on this group’s page."
NOT_FOUND = "This thread doesn’t exist, or it isn’t yours to see."
REPLY_NOT_FOUND = "This reply doesn’t exist, or it isn’t yours to see."
CANT_START = "In this Forum, only admins start threads."
CANT_REPLY = "In this Forum, only admins reply."
LOCKED = "This thread is locked: no new replies."
CANT_PIN = "Only some members can pin threads."
CANT_MODERATE = "Only moderators can do that."
NOT_YOURS = "Only its author can change it."
CANT_DELETE = "Only its author or a moderator can delete it."
NOT_HERE = "That reply isn’t in this thread."
TAKEN = "There’s already a thread (or reply) with that id."


# ─── Finding things ──────────────────────────────────────────────────────────


class Found:
    """A Forum, and what you may do in it."""

    def __init__(self, space: Space, role: str, me: uuid.UUID, module: PageModule) -> None:
        self.space, self.role, self.me, self.module = space, role, me, module
        self.settings = ForumSettings(**(module.settings or {}))
        admin = admin_or_above(space, role)
        self.moderator = can(space, role, "moderate")
        self.may_pin = can(space, role, "pinPosts")
        self.may_start = self.settings.who_can_start == Who.everyone or admin
        self.may_reply = self.settings.who_can_reply == Who.everyone or admin

    def item(self, author_id: uuid.UUID | None) -> ItemAllowed:
        mine = author_id == self.me
        return ItemAllowed(edit=mine, delete=mine or self.moderator)


def _forum_module(db: Session, space: Space, module_id: str) -> PageModule:
    module = db.get(PageModule, (space.id, module_id))
    if module is None or module.deleted_at is not None or module.type != "forum":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_FORUM)
    return module


def _forum(db: Session, space_id: uuid.UUID, module_id: str, me: uuid.UUID) -> Found:
    """The Forum, if you're in the group; 404 otherwise."""
    space, role = space_for(db, space_id, me)
    require(role is not None, MEMBERS_ONLY)
    return Found(space, role, me, _forum_module(db, space, module_id))  # type: ignore[arg-type]


def _thread(db: Session, thread_id: uuid.UUID, me: uuid.UUID) -> tuple[ForumThread, Found]:
    """The thread, if you're in its group; 404 otherwise (whether or not it exists)."""
    thread = db.get(ForumThread, thread_id)
    space, role = space_for(db, thread.space_id, me) if thread else (None, None)
    if thread is None or thread.deleted_at is not None or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    module = db.get(PageModule, (thread.space_id, thread.module_id))
    return thread, Found(space, role, me, module)  # type: ignore[arg-type]


def _reply(db: Session, reply_id: uuid.UUID, me: uuid.UUID) -> tuple[ForumReply, Found]:
    reply = db.get(ForumReply, reply_id)
    if reply is None or reply.deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=REPLY_NOT_FOUND)
    _, found = _thread(db, reply.thread_id, me)
    return reply, found


# ─── What apps get ───────────────────────────────────────────────────────────


def thread_out(thread: ForumThread, found: Found) -> ThreadOut:
    me = found.me
    seen_at = next((s.seen_at for s in thread.seen if s.account_id == me), None)
    new = [
        r
        for r in thread.replies
        if not r.deleted and r.author_id != me and (seen_at is None or r.created_at > seen_at)
    ]
    may = found.item(thread.author_id)
    return ThreadOut(
        id=thread.id,
        space_id=thread.space_id,
        module_id=thread.module_id,
        author=Person.model_validate(thread.author) if thread.author else None,
        title=thread.title,
        body=thread.body,
        tag=thread.tag,
        pinned=thread.pinned,
        locked=thread.locked,
        created_at=thread.created_at,
        edited_at=thread.edited_at,
        last_reply_at=thread.last_reply_at,
        following=any(f.account_id == me for f in thread.follows),
        seen_at=seen_at,
        new_replies=len(new),
        replies=[_reply_out(r, found) for r in thread.replies],
        allowed=ThreadAllowed(
            **may.model_dump(),
            reply=found.may_reply and not thread.locked,
            pin=found.may_pin,
            lock=found.moderator,
        ),
    )


def _reply_out(reply: ForumReply, found: Found) -> ReplyOut:
    gone = reply.deleted
    return ReplyOut(
        id=reply.id,
        parent_id=reply.parent_id,
        author=None if gone or not reply.author else Person.model_validate(reply.author),
        body="" if gone else reply.body,
        deleted=gone,
        created_at=reply.created_at,
        edited_at=reply.edited_at,
        allowed=ItemAllowed(edit=False, delete=False) if gone else found.item(reply.author_id),
    )


def _activity(thread: ThreadOut) -> datetime:
    return thread.last_reply_at or thread.created_at


def _follow(thread: ForumThread, account_id: uuid.UUID) -> None:
    if not any(f.account_id == account_id for f in thread.follows):
        thread.follows.append(ForumFollow(thread_id=thread.id, account_id=account_id))


def _see(thread: ForumThread, account_id: uuid.UUID, when: datetime) -> None:
    mine = next((s for s in thread.seen if s.account_id == account_id), None)
    if mine is None:
        thread.seen.append(ForumSeen(thread_id=thread.id, account_id=account_id, seen_at=when))
    else:
        mine.seen_at = when


# ─── Reading, and settings ───────────────────────────────────────────────────


def _forum_out(db: Session, found: Found) -> ForumOut:
    rows = db.scalars(
        select(ForumThread).where(
            ForumThread.space_id == found.space.id,
            ForumThread.module_id == found.module.id,
            ForumThread.deleted_at.is_(None),
        )
    ).unique()
    threads = [thread_out(t, found) for t in rows]
    threads.sort(key=lambda t: (not t.pinned, -_activity(t).timestamp()))
    return ForumOut(
        space_id=found.space.id,
        module_id=found.module.id,
        settings=found.settings,
        threads=threads,
        allowed=ForumAllowed(start=found.may_start, moderate=found.moderator, pin=found.may_pin),
    )


@router.get("/spaces/{space_id}/forums/{module_id}", responses=errors(401, 403, 404))
def forum(space_id: uuid.UUID, module_id: str, auth: CurrentAuth, db: DB) -> ForumOut:
    """A Forum's settings and threads, with their replies (members only)."""
    return _forum_out(db, _forum(db, space_id, module_id, auth.account.id))


@router.put("/spaces/{space_id}/forums/{module_id}/settings", responses=errors(400, 401, 403, 404))
def forum_settings(
    space_id: uuid.UUID, module_id: str, body: ForumSettings, auth: CurrentAuth, db: DB
) -> ForumOut:
    """Change the Forum's settings (moderators)."""
    found = _forum(db, space_id, module_id, auth.account.id)
    require(found.moderator, CANT_MODERATE)
    found.module.settings = body.model_dump(mode="json")
    db.commit()
    return _forum_out(db, Found(found.space, found.role, found.me, found.module))


# ─── Threads ─────────────────────────────────────────────────────────────────


@router.post(
    "/spaces/{space_id}/forums/{module_id}/threads",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409),
)
def create_thread(
    space_id: uuid.UUID, module_id: str, body: ThreadIn, auth: CurrentAuth, db: DB
) -> ThreadOut:
    """Start a thread. You follow it. Anyone @mentioned hears about it; the
    group does too, if the Forum says so."""
    me: Account = auth.account
    found = _forum(db, space_id, module_id, me.id)
    require(found.may_start, CANT_START)
    if body.id is not None and (existing := db.get(ForumThread, body.id)) is not None:
        if existing.space_id != found.space.id or existing.author_id != me.id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return thread_out(existing, found)  # sent twice
    thread = ForumThread(
        id=body.id or uuid7(),
        space_id=found.space.id,
        module_id=module_id,
        author_id=me.id,
        title=body.title,
        body=body.body,
        tag=body.tag,
    )
    db.add(thread)
    _follow(thread, me.id)
    db.flush()
    db.refresh(thread)
    notify.forum_thread_started(db, thread, found.space, me, found.settings.notify_new_threads)
    db.commit()
    return thread_out(thread, found)


@router.patch("/forum-threads/{thread_id}", responses=errors(400, 401, 403, 404))
def update_thread(
    thread_id: uuid.UUID, body: ThreadChanges, auth: CurrentAuth, db: DB
) -> ThreadOut:
    """Change a thread: its words (its author), pin it (pinPosts), lock it (moderate)."""
    thread, found = _thread(db, thread_id, auth.account.id)
    words = {
        k: v
        for k, v in body.model_dump(exclude_unset=True).items()
        if k in ("title", "body", "tag")
    }
    if words:
        require(thread.author_id == found.me, NOT_YOURS)
        changed = {
            k: v.strip()
            for k, v in words.items()
            if v is not None and v.strip() != getattr(thread, k)
        }
        if changed.get("title") == "":
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="A thread needs a title.")
        for key, value in changed.items():
            setattr(thread, key, value)
        if changed:
            thread.edited_at = datetime.now(UTC)
    if body.pinned is not None:
        require(found.may_pin, CANT_PIN)
        thread.pinned = body.pinned
    if body.locked is not None:
        require(found.moderator, CANT_MODERATE)
        thread.locked = body.locked
    db.commit()
    return thread_out(thread, found)


@router.delete(
    "/forum-threads/{thread_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404),
)
def delete_thread(thread_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Delete a thread and its replies (its author, or a moderator)."""
    thread, found = _thread(db, thread_id, auth.account.id)
    require(found.item(thread.author_id).delete, CANT_DELETE)
    thread.deleted_at = datetime.now(UTC)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/forum-threads/{thread_id}/follow", responses=errors(401, 404))
def follow_thread(thread_id: uuid.UUID, body: FollowIn, auth: CurrentAuth, db: DB) -> ThreadOut:
    """Follow a thread (hear about its replies), or stop."""
    thread, found = _thread(db, thread_id, auth.account.id)
    if body.follow:
        _follow(thread, found.me)
    else:
        thread.follows = [f for f in thread.follows if f.account_id != found.me]
    db.commit()
    return thread_out(thread, found)


@router.put("/forum-threads/{thread_id}/seen", responses=errors(401, 404))
def see_thread(thread_id: uuid.UUID, auth: CurrentAuth, db: DB) -> ThreadOut:
    """You opened it: its replies so far aren't new to you any more."""
    thread, found = _thread(db, thread_id, auth.account.id)
    _see(thread, found.me, datetime.now(UTC))
    db.commit()
    return thread_out(thread, found)


# ─── Replies ─────────────────────────────────────────────────────────────────


@router.post(
    "/forum-threads/{thread_id}/replies",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409),
)
def create_reply(thread_id: uuid.UUID, body: ReplyIn, auth: CurrentAuth, db: DB) -> ThreadOut:
    """Reply to the thread, or to a reply in it. You follow the thread from
    now on; its other followers hear about it."""
    me: Account = auth.account
    thread, found = _thread(db, thread_id, me.id)
    require(found.may_reply, CANT_REPLY)
    require(not thread.locked, LOCKED)
    if body.id is not None and (existing := db.get(ForumReply, body.id)) is not None:
        if existing.thread_id != thread.id or existing.author_id != me.id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return thread_out(thread, found)  # sent twice
    if body.parent_id is not None and not any(r.id == body.parent_id for r in thread.replies):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_HERE)
    followers = {f.account_id for f in thread.follows}
    now = datetime.now(UTC)
    reply = ForumReply(
        id=body.id or uuid7(), parent_id=body.parent_id, author_id=me.id, body=body.body
    )
    thread.replies.append(reply)
    thread.last_reply_at = now
    _follow(thread, me.id)
    _see(thread, me.id, now)
    db.flush()
    notify.forum_replied(db, thread, reply, followers, found.space, me)
    db.commit()
    db.refresh(thread)
    return thread_out(thread, found)


@router.patch("/forum-replies/{reply_id}", responses=errors(400, 401, 403, 404))
def update_reply(reply_id: uuid.UUID, body: ReplyChanges, auth: CurrentAuth, db: DB) -> ThreadOut:
    reply, found = _reply(db, reply_id, auth.account.id)
    require(reply.author_id == found.me, NOT_YOURS)
    if body.body.strip() != reply.body:
        reply.body = body.body.strip()
        reply.edited_at = datetime.now(UTC)
        db.commit()
    return thread_out(reply.thread, found)


@router.delete("/forum-replies/{reply_id}", responses=errors(401, 403, 404))
def delete_reply(reply_id: uuid.UUID, auth: CurrentAuth, db: DB) -> ThreadOut:
    """Delete a reply (its author, or a moderator). One that others answered
    stays as "[deleted]". Gives back its thread."""
    reply, found = _reply(db, reply_id, auth.account.id)
    require(found.item(reply.author_id).delete, CANT_DELETE)
    thread = reply.thread
    if any(r.parent_id == reply.id for r in thread.replies):
        reply.deleted, reply.body = True, ""
    else:
        thread.replies.remove(reply)
    db.commit()
    db.refresh(thread)
    return thread_out(thread, found)
