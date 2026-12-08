"""Who's in a conversation, who blocked whom, and unread counts (Cycle 14).

Used by the Messages endpoints (routes.py), live updates (app/live/changes.py)
and pushes (app/notifications/notify.py and push.py).
"""

import uuid
from datetime import datetime

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.chat.models import Block, Conversation, ConversationMember, Message
from app.pages.models import PageModule
from app.spaces.models import Membership


def people_in(db: Session, conversation: Conversation) -> set[uuid.UUID]:
    """Who's in it now: the group's members, or the members who haven't left."""
    if conversation.kind == "group":
        return set(
            db.scalars(
                select(Membership.account_id).where(Membership.space_id == conversation.space_id)
            )
        )
    return set(
        db.scalars(
            select(ConversationMember.account_id).where(
                ConversationMember.conversation_id == conversation.id,
                ConversationMember.left_at.is_(None),
            )
        )
    )


def blocked_with(db: Session, account_id: uuid.UUID) -> set[uuid.UUID]:
    """Everyone this person blocked, and everyone who blocked them."""
    rows = db.execute(
        select(Block.account_id, Block.blocked_id).where(
            or_(Block.account_id == account_id, Block.blocked_id == account_id)
        )
    ).all()
    return {b if a == account_id else a for a, b in rows}


def blocked_by(db: Session, account_id: uuid.UUID) -> set[uuid.UUID]:
    """Only the people this person blocked."""
    return set(db.scalars(select(Block.blocked_id).where(Block.account_id == account_id)))


def direct_key(a: uuid.UUID, b: uuid.UUID) -> str:
    low, high = sorted((str(a), str(b)))
    return f"{low}:{high}"


def other_person(conversation: Conversation, me: uuid.UUID) -> uuid.UUID | None:
    """In a direct conversation, the other person."""
    if conversation.kind != "direct" or not conversation.direct_key:
        return None
    ids = [uuid.UUID(part) for part in conversation.direct_key.split(":")]
    others = [i for i in ids if i != me]
    return others[0] if others else None


def my_conversations(db: Session, me: uuid.UUID) -> list[Conversation]:
    """Yours: direct and small ones you're in, and the chats of your groups
    whose Chat module is on the page. A direct conversation with someone you
    blocked is left out."""
    mine = select(ConversationMember.conversation_id).where(
        ConversationMember.account_id == me, ConversationMember.left_at.is_(None)
    )
    my_spaces = select(Membership.space_id).where(Membership.account_id == me)
    on_page = select(PageModule.id).where(
        PageModule.space_id == Conversation.space_id,
        PageModule.id == Conversation.module_id,
        PageModule.deleted_at.is_(None),
    )
    found = db.scalars(
        select(Conversation).where(
            or_(
                (Conversation.kind != "group") & Conversation.id.in_(mine),
                (Conversation.kind == "group")
                & Conversation.space_id.in_(my_spaces)
                & on_page.exists(),
            )
        )
    ).unique()
    hidden = blocked_by(db, me)
    return [c for c in found if other_person(c, me) not in hidden]


def read_from(db: Session, conversation: Conversation, me: uuid.UUID) -> datetime | None:
    """Where your unread messages start: how far you've read, or else when
    you joined (the conversation, or the group)."""
    row = db.get(ConversationMember, (conversation.id, me))
    if row is not None and row.read_at is not None:
        return row.read_at
    if conversation.kind == "group":
        return db.scalar(
            select(Membership.joined_at).where(
                Membership.space_id == conversation.space_id, Membership.account_id == me
            )
        )
    return row.joined_at if row is not None else None


def unread(db: Session, conversation: Conversation, me: uuid.UUID) -> int:
    """Messages from others, not deleted, since you last read it."""
    since = read_from(db, conversation, me)
    query = select(func.count()).where(
        Message.conversation_id == conversation.id,
        Message.deleted_at.is_(None),
        or_(Message.author_id.is_(None), Message.author_id != me),
    )
    if since is not None:
        query = query.where(Message.created_at > since)
    return db.scalar(query) or 0


def total_unread(db: Session, me: uuid.UUID) -> int:
    """Unread in all your conversations: the Messages tab's number, and part
    of the app's badge."""
    return sum(unread(db, c, me) for c in my_conversations(db, me))
