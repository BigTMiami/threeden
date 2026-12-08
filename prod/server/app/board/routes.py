"""A group's Board: posts, comments, likes, pins and "seen" (Cycle 13).

    GET    /spaces/{id}/boards/{module}            any member
    POST   /spaces/{id}/boards/{module}/posts      postAnnouncements
    PATCH  /board-posts/{id}                       its author
    DELETE /board-posts/{id}                       its author, or moderate
    PUT    /board-posts/{id}/pin                   pinPosts
    PUT    /board-posts/{id}/like                  any member
    PUT    /board-posts/{id}/seen                  any member
    POST   /board-posts/{id}/comments              any member
    PATCH  /board-comments/{id}                    its author
    DELETE /board-comments/{id}                    its author, or moderate

docs/dev_plan_3.md, Cycle 13's design note, has the rest.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.sessions import CurrentAuth
from app.board.models import BoardComment, BoardLike, BoardPost, BoardSeen
from app.board.schemas import (
    BoardAllowed,
    BoardOut,
    CommentChanges,
    CommentIn,
    CommentOut,
    ItemAllowed,
    LikeIn,
    PinFor,
    PinIn,
    PostAllowed,
    PostChanges,
    PostIn,
    PostOut,
    SeenIn,
)
from app.core.db import get_db
from app.core.ids import uuid7
from app.notifications import notify
from app.pages.models import PageModule
from app.spaces.access import can, require, space_for
from app.spaces.models import Space
from app.spaces.schemas import Person, errors

router = APIRouter(prefix="/api/v1", tags=["board"])

DB = Annotated[Session, Depends(get_db)]

MEMBERS_ONLY = "Only the group’s members can see its Board."
NO_BOARD = "There’s no Board with that id on this group’s page."
NOT_FOUND = "This post doesn’t exist, or it isn’t yours to see."
COMMENT_NOT_FOUND = "This comment doesn’t exist, or it isn’t yours to see."
CANT_POST = "Only some members can post on this Board."
CANT_PIN = "Only some members can pin posts."
NOT_YOURS = "Only its author can change it."
CANT_DELETE = "Only its author or a moderator can delete it."
EMPTY = "A post needs some words."
TAKEN = "There’s already a post (or comment) with that id."

PIN_LENGTHS = {
    PinFor.day: timedelta(days=1),
    PinFor.three_days: timedelta(days=3),
    PinFor.week: timedelta(days=7),
    PinFor.two_weeks: timedelta(days=14),
    PinFor.forever: None,
}


# ─── Finding things ──────────────────────────────────────────────────────────


class Found:
    """Where something is, and what you may do there."""

    def __init__(self, space: Space, role: str, me: uuid.UUID) -> None:
        self.space, self.role, self.me = space, role, me
        self.may_post = can(space, role, "postAnnouncements")
        self.may_pin = can(space, role, "pinPosts")
        self.moderator = can(space, role, "moderate")

    def item(self, author_id: uuid.UUID | None) -> ItemAllowed:
        mine = author_id == self.me
        return ItemAllowed(edit=mine, delete=mine or self.moderator)


def _board(db: Session, space_id: uuid.UUID, module_id: str, me: uuid.UUID) -> Found:
    """The Board, if you're in the group; 404 otherwise."""
    space, role = space_for(db, space_id, me)
    require(role is not None, MEMBERS_ONLY)
    module = db.get(PageModule, (space.id, module_id))
    if module is None or module.deleted_at is not None or module.type != "announcements":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_BOARD)
    return Found(space, role, me)  # type: ignore[arg-type]


def _post(db: Session, post_id: uuid.UUID, me: uuid.UUID) -> tuple[BoardPost, Found]:
    """The post, if you're in its group; 404 otherwise (whether or not it exists)."""
    post = db.get(BoardPost, post_id)
    space, role = space_for(db, post.space_id, me) if post else (None, None)
    if post is None or post.deleted_at is not None or role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return post, Found(space, role, me)  # type: ignore[arg-type]


def _comment(db: Session, comment_id: uuid.UUID, me: uuid.UUID) -> tuple[BoardComment, Found]:
    comment = db.get(BoardComment, comment_id)
    if comment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=COMMENT_NOT_FOUND)
    _, found = _post(db, comment.post_id, me)
    return comment, found


# ─── What apps get ───────────────────────────────────────────────────────────


def _pinned(post: BoardPost, now: datetime) -> bool:
    return post.pinned_at is not None and (post.pin_until is None or post.pin_until > now)


def post_out(post: BoardPost, found: Found, now: datetime | None = None) -> PostOut:
    now = now or datetime.now(UTC)
    return PostOut(
        id=post.id,
        space_id=post.space_id,
        module_id=post.module_id,
        author=Person.model_validate(post.author) if post.author else None,
        title=post.title,
        body=post.body,
        pinned=_pinned(post, now),
        pinned_at=post.pinned_at,
        pin_until=post.pin_until,
        created_at=post.created_at,
        edited_at=post.edited_at,
        liked_by=[like.account_id for like in post.likes],
        seen=post.author_id == found.me or any(s.account_id == found.me for s in post.seen),
        comments=[_comment_out(c, found) for c in post.comments],
        allowed=PostAllowed(**found.item(post.author_id).model_dump(), pin=found.may_pin),
    )


def _comment_out(comment: BoardComment, found: Found) -> CommentOut:
    return CommentOut(
        id=comment.id,
        author=Person.model_validate(comment.author) if comment.author else None,
        body=comment.body,
        created_at=comment.created_at,
        edited_at=comment.edited_at,
        allowed=found.item(comment.author_id),
    )


def _sorted(posts: list[PostOut]) -> list[PostOut]:
    """Pinned first (the latest pin first), then newest first."""
    pinned = sorted((p for p in posts if p.pinned), key=lambda p: p.pinned_at, reverse=True)  # type: ignore[arg-type,return-value]
    rest = sorted((p for p in posts if not p.pinned), key=lambda p: p.created_at, reverse=True)
    return pinned + rest


# ─── Reading ─────────────────────────────────────────────────────────────────


@router.get("/spaces/{space_id}/boards/{module_id}", responses=errors(401, 403, 404))
def board(space_id: uuid.UUID, module_id: str, auth: CurrentAuth, db: DB) -> BoardOut:
    """A Board's posts, with their comments (members only)."""
    found = _board(db, space_id, module_id, auth.account.id)
    rows = db.scalars(
        select(BoardPost).where(
            BoardPost.space_id == found.space.id,
            BoardPost.module_id == module_id,
            BoardPost.deleted_at.is_(None),
        )
    ).unique()
    now = datetime.now(UTC)
    posts = _sorted([post_out(p, found, now) for p in rows])
    return BoardOut(
        space_id=found.space.id,
        module_id=module_id,
        posts=posts,
        unread=sum(not p.seen for p in posts),
        allowed=BoardAllowed(post=found.may_post, pin=found.may_pin, moderate=found.moderator),
    )


# ─── Posts ───────────────────────────────────────────────────────────────────


@router.post(
    "/spaces/{space_id}/boards/{module_id}/posts",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409),
)
def create_post(
    space_id: uuid.UUID, module_id: str, body: PostIn, auth: CurrentAuth, db: DB
) -> PostOut:
    """Post on the Board. The group hears about it (unless they muted it), and
    anyone @mentioned hears that instead."""
    me: Account = auth.account
    found = _board(db, space_id, module_id, me.id)
    require(found.may_post, CANT_POST)
    if not (body.title or body.body):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=EMPTY)
    if body.id is not None and (existing := db.get(BoardPost, body.id)) is not None:
        if existing.space_id != found.space.id or existing.author_id != me.id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return post_out(existing, found)  # sent twice
    post = BoardPost(
        id=body.id or uuid7(),
        space_id=found.space.id,
        module_id=module_id,
        author_id=me.id,
        title=body.title,
        body=body.body,
    )
    db.add(post)
    db.flush()
    db.refresh(post)
    notify.board_posted(db, post, found.space, me)
    db.commit()
    return post_out(post, found)


@router.patch("/board-posts/{post_id}", responses=errors(400, 401, 403, 404))
def update_post(post_id: uuid.UUID, body: PostChanges, auth: CurrentAuth, db: DB) -> PostOut:
    """Change a post's title or words (its author)."""
    post, found = _post(db, post_id, auth.account.id)
    require(post.author_id == found.me, NOT_YOURS)
    title = post.title if body.title is None else body.title.strip()
    words = post.body if body.body is None else body.body.strip()
    if not (title or words):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=EMPTY)
    if (title, words) != (post.title, post.body):
        post.title, post.body = title, words
        post.edited_at = datetime.now(UTC)
        db.commit()
    return post_out(post, found)


@router.delete(
    "/board-posts/{post_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404),
)
def delete_post(post_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Delete a post (its author, or a moderator)."""
    post, found = _post(db, post_id, auth.account.id)
    require(found.item(post.author_id).delete, CANT_DELETE)
    post.deleted_at = datetime.now(UTC)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.put("/board-posts/{post_id}/pin", responses=errors(401, 403, 404))
def pin_post(post_id: uuid.UUID, body: PinIn, auth: CurrentAuth, db: DB) -> PostOut:
    """Pin a post for a while (or until unpinned), or unpin it."""
    post, found = _post(db, post_id, auth.account.id)
    require(found.may_pin, CANT_PIN)
    if body.pin is None:
        post.pinned_at = post.pinned_by = post.pin_until = None
    else:
        now = datetime.now(UTC)
        length = PIN_LENGTHS[body.pin]
        post.pinned_at, post.pinned_by = now, found.me
        post.pin_until = now + length if length else None
    db.commit()
    return post_out(post, found)


@router.put("/board-posts/{post_id}/like", responses=errors(401, 404))
def like_post(post_id: uuid.UUID, body: LikeIn, auth: CurrentAuth, db: DB) -> PostOut:
    post, found = _post(db, post_id, auth.account.id)
    mine = db.get(BoardLike, (post.id, found.me))
    if body.like and mine is None:
        post.likes.append(BoardLike(post_id=post.id, account_id=found.me))
    elif not body.like and mine is not None:
        post.likes.remove(mine)
    db.commit()
    return post_out(post, found)


@router.put("/board-posts/{post_id}/seen", responses=errors(401, 404))
def see_post(post_id: uuid.UUID, body: SeenIn, auth: CurrentAuth, db: DB) -> PostOut:
    """Mark it seen (or unread again). Only you see this."""
    post, found = _post(db, post_id, auth.account.id)
    mine = db.get(BoardSeen, (post.id, found.me))
    if body.seen and mine is None:
        post.seen.append(BoardSeen(post_id=post.id, account_id=found.me))
    elif not body.seen and mine is not None:
        post.seen.remove(mine)
    db.commit()
    return post_out(post, found)


# ─── Comments ────────────────────────────────────────────────────────────────


@router.post(
    "/board-posts/{post_id}/comments",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 404, 409),
)
def create_comment(post_id: uuid.UUID, body: CommentIn, auth: CurrentAuth, db: DB) -> PostOut:
    """Comment on a post. Its author hears about it, and so do earlier
    commenters ("also commented")."""
    me: Account = auth.account
    post, found = _post(db, post_id, me.id)
    if body.id is not None and (existing := db.get(BoardComment, body.id)) is not None:
        if existing.post_id != post.id or existing.author_id != me.id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return post_out(post, found)  # sent twice
    comment = BoardComment(id=body.id or uuid7(), post_id=post.id, author_id=me.id, body=body.body)
    post.comments.append(comment)
    db.flush()
    notify.board_commented(db, post, comment, found.space, me)
    db.commit()
    db.refresh(post)
    return post_out(post, found)


@router.patch("/board-comments/{comment_id}", responses=errors(400, 401, 403, 404))
def update_comment(
    comment_id: uuid.UUID, body: CommentChanges, auth: CurrentAuth, db: DB
) -> PostOut:
    comment, found = _comment(db, comment_id, auth.account.id)
    require(comment.author_id == found.me, NOT_YOURS)
    if body.body.strip() != comment.body:
        comment.body = body.body.strip()
        comment.edited_at = datetime.now(UTC)
        db.commit()
    return post_out(comment.post, found)


@router.delete("/board-comments/{comment_id}", responses=errors(401, 403, 404))
def delete_comment(comment_id: uuid.UUID, auth: CurrentAuth, db: DB) -> PostOut:
    """Delete a comment (its author, or a moderator). Gives back its post."""
    comment, found = _comment(db, comment_id, auth.account.id)
    require(found.item(comment.author_id).delete, CANT_DELETE)
    post = comment.post
    post.comments.remove(comment)
    db.commit()
    return post_out(post, found)
