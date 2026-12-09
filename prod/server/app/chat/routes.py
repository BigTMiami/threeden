"""Messages: conversations, messages, reactions, read state and blocks (Cycle 14).

    GET    /conversations                          yours, newest first
    POST   /conversations                          start one (or open your direct one)
    GET    /conversations/{id}                     with its newest messages
    GET    /conversations/{id}/messages?before=…   earlier messages
    PATCH  /conversations/{id}                     rename (small)
    POST   /conversations/{id}/leave               leave (small)
    PUT    /conversations/{id}/read                read up to a message
    POST   /conversations/{id}/messages            send
    PATCH  /messages/{id}                          edit (its author)
    DELETE /messages/{id}                          delete (its author, or a group's moderator)
    PUT    /messages/{id}/reactions                react, or take it back
    GET    /spaces/{id}/chats/{module}             a group's chat (made the first time)
    GET    /me/blocks                              who you blocked
    PUT    /me/blocks/{account_id}                 block or unblock someone
    GET    /me/group-messages?before=…             your groups' chats, together, for Home
    PUT    /conversations/{id}/home                show or hide a group's chat on Home

docs/dev_plan_3.md, Cycle 14's design note, has the rest (and Cycle 16's, for Home).
"""

import uuid
from datetime import UTC, datetime
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.sessions import CurrentAuth
from app.chat import people as chat_people
from app.chat.models import Block, Conversation, ConversationMember, Message, MessageReaction
from app.chat.schemas import (
    HOME_PAGE,
    PAGE,
    BlockIn,
    BlocksOut,
    ConversationAllowed,
    ConversationBrief,
    ConversationChanges,
    ConversationIn,
    ConversationKind,
    ConversationList,
    ConversationOut,
    HomeIn,
    HomeMessage,
    HomeMessages,
    MessageAllowed,
    MessageChanges,
    MessageIn,
    MessageOut,
    MessagePage,
    Quote,
    Reaction,
    ReactionIn,
    ReactionOut,
    ReadIn,
    ReadOut,
)
from app.core.db import get_db
from app.core.ids import uuid7
from app.notifications import notify
from app.pages.models import PageModule
from app.spaces.access import can, require, space_for
from app.spaces.models import Membership, Space
from app.spaces.schemas import Person, SpaceBrief, errors

router = APIRouter(prefix="/api/v1", tags=["chat"])

DB = Annotated[Session, Depends(get_db)]

NOT_FOUND = "This conversation doesn’t exist, or you’re not in it."
MESSAGE_NOT_FOUND = "This message doesn’t exist, or you’re not in its conversation."
MEMBERS_ONLY = "Only the group’s members can see its chat."
NO_CHAT = "There’s no Chat with that id on this group’s page."
STRANGERS = "You can only message people you share a group with."
BLOCKED = "You can’t message this person."
NOT_YOURS = "Only its author can change it."
CANT_DELETE = "Only its author can delete it."
GONE = "This message was deleted."
NOT_HERE = "That message isn’t in this conversation."
ONLY_SMALL_RENAME = "Only a conversation started with a few people can be renamed."
ONLY_SMALL_LEAVE = (
    "Only a conversation started with a few people can be left. "
    "To leave a group’s chat, leave the group."
)
TAKEN = "There’s already a conversation (or message) with that id."
NO_ONE = "There’s no such person."
NOT_YOURSELF = "You can’t block yourself."
ONLY_GROUP_HOME = "Only a group’s chat is shown on Home."


# ─── Finding things ──────────────────────────────────────────────────────────


class Found:
    """A conversation you're in, and what you may do there."""

    def __init__(self, db: Session, conversation: Conversation, me: uuid.UUID) -> None:
        self.conversation, self.me = conversation, me
        self.space: Space | None = None
        self.moderator = False
        if conversation.kind == "group":
            space, role = space_for(db, conversation.space_id, me)  # type: ignore[arg-type]
            self.space, self.moderator = space, can(space, role, "moderate")
        other = chat_people.other_person(conversation, me)
        blocks = chat_people.blocked_with(db, me) if other else set()
        self.blocked_by_me = other in chat_people.blocked_by(db, me) if other else False
        self.may_send = other not in blocks

    def message_allowed(self, message: Message) -> MessageAllowed:
        if message.deleted_at is not None:
            return MessageAllowed(edit=False, delete=False)
        mine = message.author_id == self.me
        return MessageAllowed(edit=mine, delete=mine or self.moderator)


def _in_it(db: Session, conversation: Conversation, me: uuid.UUID) -> bool:
    if conversation.kind == "group":
        module = db.get(PageModule, (conversation.space_id, conversation.module_id))
        member = db.get(Membership, (conversation.space_id, me))
        return member is not None and module is not None and module.deleted_at is None
    row = db.get(ConversationMember, (conversation.id, me))
    return row is not None and row.left_at is None


def _conversation(db: Session, conversation_id: uuid.UUID, me: uuid.UUID) -> Found:
    """The conversation, if you're in it; 404 otherwise (whether or not it exists)."""
    conversation = db.get(Conversation, conversation_id)
    if conversation is None or not _in_it(db, conversation, me):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return Found(db, conversation, me)


def _message(db: Session, message_id: uuid.UUID, me: uuid.UUID) -> tuple[Message, Found]:
    message = db.get(Message, message_id)
    conversation = db.get(Conversation, message.conversation_id) if message else None
    if message is None or conversation is None or not _in_it(db, conversation, me):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=MESSAGE_NOT_FOUND)
    return message, Found(db, conversation, me)


# ─── What apps get ───────────────────────────────────────────────────────────


def _person(account: Account | None) -> Person | None:
    return Person.model_validate(account) if account else None


def _quote(message: Message | None) -> Quote | None:
    if message is None:
        return None
    deleted = message.deleted_at is not None
    return Quote(
        id=message.id,
        author=_person(message.author),
        body="" if deleted else message.body[:200],
        deleted=deleted,
    )


def message_out(message: Message, found: Found) -> MessageOut:
    by_emoji: dict[str, list[uuid.UUID]] = {}
    for reaction in message.reactions:
        by_emoji.setdefault(reaction.emoji, []).append(reaction.account_id)
    deleted = message.deleted_at is not None
    return MessageOut(
        id=message.id,
        conversation_id=message.conversation_id,
        author=_person(message.author),
        body="" if deleted else message.body,
        reply_to=_quote(message.reply_to),
        created_at=message.created_at,
        edited_at=message.edited_at,
        deleted=deleted,
        reactions=[
            ReactionOut(emoji=Reaction(e), people=by_emoji[e]) for e in Reaction if e in by_emoji
        ],
        allowed=found.message_allowed(message),
    )


def _newest(db: Session, conversation_id: uuid.UUID, before: Message | None = None):
    """Up to PAGE messages (oldest first), and whether there are earlier ones."""
    query = select(Message).where(Message.conversation_id == conversation_id)
    if before is not None:
        query = query.where(
            tuple_(Message.created_at, Message.id) < tuple_(before.created_at, before.id)
        )
    rows = list(
        db.scalars(query.order_by(Message.created_at.desc(), Message.id.desc()).limit(PAGE + 1))
    )
    return list(reversed(rows[:PAGE])), len(rows) > PAGE


def _people(db: Session, conversation: Conversation) -> list[Person]:
    if conversation.kind == "group":
        return []
    rows = db.scalars(
        select(ConversationMember).where(
            ConversationMember.conversation_id == conversation.id,
            ConversationMember.left_at.is_(None),
        )
    ).unique()
    return sorted((Person.model_validate(r.account) for r in rows), key=lambda p: p.name.lower())


def brief(db: Session, found: Found) -> ConversationBrief:
    conversation, me = found.conversation, found.me
    last = db.scalar(
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(1)
    )
    row = db.get(ConversationMember, (conversation.id, me))
    small = conversation.kind == "small"
    return ConversationBrief(
        id=conversation.id,
        kind=ConversationKind(conversation.kind),
        name=conversation.name,
        space=SpaceBrief.model_validate(found.space) if found.space else None,
        module_id=conversation.module_id,
        people=_people(db, conversation),
        created_at=conversation.created_at,
        last_message=message_out(last, found) if last else None,
        unread=chat_people.unread(db, conversation, me),
        read_at=row.read_at if row else None,
        blocked_by_me=found.blocked_by_me,
        on_home=conversation.kind == "group" and (row is None or row.on_home),
        allowed=ConversationAllowed(send=found.may_send, rename=small, leave=small),
    )


def conversation_out(db: Session, found: Found) -> ConversationOut:
    messages, more = _newest(db, found.conversation.id)
    return ConversationOut(
        **brief(db, found).model_dump(),
        messages=[message_out(m, found) for m in messages],
        more=more,
    )


# ─── Conversations ───────────────────────────────────────────────────────────


@router.get("/conversations", responses=errors(401))
def conversations(auth: CurrentAuth, db: DB) -> ConversationList:
    """Your conversations, the one with the newest message first, with their unread counts."""
    me = auth.account.id
    found = [Found(db, c, me) for c in chat_people.my_conversations(db, me)]
    briefs = [brief(db, f) for f in found]
    briefs.sort(
        key=lambda b: b.last_message.created_at if b.last_message else b.created_at, reverse=True
    )
    return ConversationList(conversations=briefs, unread=sum(b.unread for b in briefs))


def _share_a_group(db: Session, me: uuid.UUID, people: set[uuid.UUID]) -> set[uuid.UUID]:
    """Those of `people` who are in at least one of your groups."""
    my_spaces = select(Membership.space_id).where(Membership.account_id == me)
    return set(
        db.scalars(
            select(Membership.account_id).where(
                Membership.space_id.in_(my_spaces), Membership.account_id.in_(people)
            )
        )
    )


@router.post("/conversations", responses=errors(400, 401, 403, 409))
def start_conversation(body: ConversationIn, auth: CurrentAuth, db: DB) -> ConversationOut:
    """One person: your direct conversation with them (made if you don't have
    one yet). Two or more: a new small conversation, with you in it too."""
    me: Account = auth.account
    people = set(body.people) - {me.id}
    if not people:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Choose someone to message.")
    require(_share_a_group(db, me.id, people) == people, STRANGERS)
    if len(people) == 1:
        (other,) = people
        require(other not in chat_people.blocked_with(db, me.id), BLOCKED)
        return _direct(db, me, other, body.id)

    if body.id is not None and (existing := db.get(Conversation, body.id)) is not None:
        if existing.created_by != me.id or existing.kind != "small":
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return conversation_out(db, _conversation(db, existing.id, me.id))  # sent twice
    conversation = Conversation(
        id=body.id or uuid7(), kind="small", name=body.name, created_by=me.id
    )
    conversation.members = [
        ConversationMember(account_id=account_id) for account_id in sorted({me.id, *people})
    ]
    db.add(conversation)
    db.commit()
    return conversation_out(db, _conversation(db, conversation.id, me.id))


def _direct(
    db: Session, me: Account, other: uuid.UUID, wanted: uuid.UUID | None
) -> ConversationOut:
    key = chat_people.direct_key(me.id, other)
    existing = db.scalar(select(Conversation).where(Conversation.direct_key == key))
    if existing is None:
        conversation = Conversation(
            id=wanted or uuid7(), kind="direct", direct_key=key, created_by=me.id
        )
        conversation.members = [
            ConversationMember(account_id=me.id),
            ConversationMember(account_id=other),
        ]
        db.add(conversation)
        try:
            db.commit()
        except IntegrityError:  # someone started it at the same moment
            db.rollback()
            existing = db.scalar(select(Conversation).where(Conversation.direct_key == key))
            if existing is None:
                raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN) from None
        else:
            existing = conversation
    return conversation_out(db, _conversation(db, existing.id, me.id))


@router.get("/conversations/{conversation_id}", responses=errors(401, 404))
def conversation(conversation_id: uuid.UUID, auth: CurrentAuth, db: DB) -> ConversationOut:
    """A conversation, with its newest messages."""
    return conversation_out(db, _conversation(db, conversation_id, auth.account.id))


@router.get("/conversations/{conversation_id}/messages", responses=errors(400, 401, 404))
def earlier_messages(
    conversation_id: uuid.UUID,
    auth: CurrentAuth,
    db: DB,
    before: Annotated[uuid.UUID, Query(description="The oldest message you have")],
) -> MessagePage:
    """The messages just before one you have, a page at a time."""
    found = _conversation(db, conversation_id, auth.account.id)
    start = db.get(Message, before)
    if start is None or start.conversation_id != conversation_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_HERE)
    messages, more = _newest(db, conversation_id, start)
    return MessagePage(messages=[message_out(m, found) for m in messages], more=more)


@router.patch("/conversations/{conversation_id}", responses=errors(400, 401, 403, 404))
def rename_conversation(
    conversation_id: uuid.UUID, body: ConversationChanges, auth: CurrentAuth, db: DB
) -> ConversationOut:
    """Rename a small conversation (anyone in it). An empty name lists its people instead."""
    found = _conversation(db, conversation_id, auth.account.id)
    require(found.conversation.kind == "small", ONLY_SMALL_RENAME)
    if found.conversation.name != body.name:
        found.conversation.name = body.name
        db.commit()
    return conversation_out(db, found)


@router.post(
    "/conversations/{conversation_id}/leave",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404),
)
def leave_conversation(conversation_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Leave a small conversation. The others keep it, and your messages stay."""
    found = _conversation(db, conversation_id, auth.account.id)
    require(found.conversation.kind == "small", ONLY_SMALL_LEAVE)
    row = db.get(ConversationMember, (conversation_id, found.me))
    now = datetime.now(UTC)
    row.left_at = now  # type: ignore[union-attr]
    found.conversation.updated_at = now  # tells the others (a live message)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _mark_read(db: Session, conversation: Conversation, me: uuid.UUID, up_to: datetime) -> None:
    row = db.get(ConversationMember, (conversation.id, me))
    if row is None:  # a group's chat: your row only holds how far you've read
        db.execute(
            insert(ConversationMember)
            .values(conversation_id=conversation.id, account_id=me, read_at=up_to)
            .on_conflict_do_nothing()
        )
        return
    if row.read_at is None or row.read_at < up_to:
        row.read_at = up_to


@router.put("/conversations/{conversation_id}/read", responses=errors(400, 401, 404))
def read_conversation(
    conversation_id: uuid.UUID, body: ReadIn, auth: CurrentAuth, db: DB
) -> ReadOut:
    """You've read it up to this message. Gives back what's still unread."""
    me = auth.account.id
    found = _conversation(db, conversation_id, me)
    message = db.get(Message, body.up_to)
    if message is None or message.conversation_id != conversation_id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_HERE)
    _mark_read(db, found.conversation, me, message.created_at)
    db.commit()
    return ReadOut(
        unread=chat_people.unread(db, found.conversation, me),
        total=chat_people.total_unread(db, me),
    )


# ─── Group chats on Home (Cycle 16) ──────────────────────────────────────────


@router.get("/me/group-messages", responses=errors(401, 404))
def group_messages(
    auth: CurrentAuth,
    db: DB,
    before: Annotated[uuid.UUID | None, Query(description="A message id: those before it")] = None,
) -> HomeMessages:
    """The newest messages from all your groups' chats together, newest first,
    for Home. Leaves out deleted messages and the chats you hid from Home."""
    me = auth.account.id
    mark = _message(db, before, me)[0] if before is not None else None
    hidden = set(
        db.scalars(
            select(ConversationMember.conversation_id).where(
                ConversationMember.account_id == me, ConversationMember.on_home.is_(False)
            )
        )
    )
    chats = {
        c.id: c
        for c in chat_people.my_conversations(db, me)
        if c.kind == "group" and c.id not in hidden
    }
    if not chats:
        return HomeMessages(messages=[], more=False)
    query = select(Message).where(Message.conversation_id.in_(chats), Message.deleted_at.is_(None))
    if mark is not None:
        query = query.where(
            tuple_(Message.created_at, Message.id) < tuple_(mark.created_at, mark.id)
        )
    rows = list(
        db.scalars(
            query.order_by(Message.created_at.desc(), Message.id.desc()).limit(HOME_PAGE + 1)
        )
    )
    found: dict[uuid.UUID, Found] = {}
    read_from: dict[uuid.UUID, datetime | None] = {}
    out: list[HomeMessage] = []
    for message in rows[:HOME_PAGE]:
        chat = chats[message.conversation_id]
        if chat.id not in found:
            found[chat.id] = Found(db, chat, me)
            read_from[chat.id] = chat_people.read_from(db, chat, me)
        since = read_from[chat.id]
        out.append(
            HomeMessage(
                **message_out(message, found[chat.id]).model_dump(),
                space=SpaceBrief.model_validate(found[chat.id].space),
                module_id=chat.module_id or "",
                unread=message.author_id != me and (since is None or message.created_at > since),
            )
        )
    return HomeMessages(messages=out, more=len(rows) > HOME_PAGE)


@router.put("/conversations/{conversation_id}/home", responses=errors(400, 401, 404))
def show_on_home(
    conversation_id: uuid.UUID, body: HomeIn, auth: CurrentAuth, db: DB
) -> ConversationBrief:
    """Show a group's chat on your Home, or hide it. It's your choice alone."""
    me = auth.account.id
    found = _conversation(db, conversation_id, me)
    if found.conversation.kind != "group":
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=ONLY_GROUP_HOME)
    row = db.get(ConversationMember, (conversation_id, me))
    if row is None:  # a group's chat: your row holds only your own choices
        row = ConversationMember(conversation_id=conversation_id, account_id=me)
        db.add(row)
    row.on_home = body.shown
    db.commit()
    return brief(db, found)


# ─── A group's chat ──────────────────────────────────────────────────────────


@router.get("/spaces/{space_id}/chats/{module_id}", responses=errors(401, 403, 404))
def group_chat(space_id: uuid.UUID, module_id: str, auth: CurrentAuth, db: DB) -> ConversationOut:
    """A group's Chat module: its conversation, with everyone in the group.
    It's made the first time anyone asks."""
    me = auth.account.id
    space, role = space_for(db, space_id, me)
    require(role is not None, MEMBERS_ONLY)
    module = db.get(PageModule, (space.id, module_id))
    if module is None or module.deleted_at is not None or module.type != "chat":
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_CHAT)
    found = db.scalar(
        select(Conversation).where(
            Conversation.space_id == space.id, Conversation.module_id == module_id
        )
    )
    if found is None:
        name = module.title if module.title not in ("", "Chat") else ""
        db.execute(
            insert(Conversation)
            .values(
                id=uuid7(),
                kind="group",
                name=name,
                space_id=space.id,
                module_id=module_id,
                created_by=me,
            )
            .on_conflict_do_nothing()
        )
        db.commit()
        found = db.scalar(
            select(Conversation).where(
                Conversation.space_id == space.id, Conversation.module_id == module_id
            )
        )
    return conversation_out(db, Found(db, found, me))  # type: ignore[arg-type]


# ─── Messages ────────────────────────────────────────────────────────────────


@router.post(
    "/conversations/{conversation_id}/messages",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 409),
)
def send_message(
    conversation_id: uuid.UUID, body: MessageIn, auth: CurrentAuth, db: DB
) -> MessageOut:
    """Send a message. In a direct or small conversation, the others get a
    push; in a group's chat, only the people @mentioned do."""
    me: Account = auth.account
    found = _conversation(db, conversation_id, me.id)
    require(found.may_send, BLOCKED)
    if body.id is not None and (existing := db.get(Message, body.id)) is not None:
        if existing.conversation_id != conversation_id or existing.author_id != me.id:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=TAKEN)
        return message_out(existing, found)  # sent twice
    if body.reply_to_id is not None:
        quoted = db.get(Message, body.reply_to_id)
        if quoted is None or quoted.conversation_id != conversation_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_HERE)
    now = datetime.now(UTC)
    message = Message(
        id=body.id or uuid7(),
        conversation_id=conversation_id,
        author_id=me.id,
        body=body.body,
        reply_to_id=body.reply_to_id,
        created_at=now,
    )
    db.add(message)
    found.conversation.last_message_at = now
    _mark_read(db, found.conversation, me.id, now)  # you've read your own message
    db.flush()
    db.refresh(message)
    notify.message_sent(
        db,
        found.conversation,
        message,
        me,
        people=chat_people.people_in(db, found.conversation),
        space=found.space,
    )
    db.commit()
    return message_out(message, found)


@router.patch("/messages/{message_id}", responses=errors(400, 401, 403, 404))
def edit_message(
    message_id: uuid.UUID, body: MessageChanges, auth: CurrentAuth, db: DB
) -> MessageOut:
    """Change a message's words (its author)."""
    message, found = _message(db, message_id, auth.account.id)
    if message.deleted_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=GONE)
    require(message.author_id == found.me, NOT_YOURS)
    if body.body != message.body:
        message.body = body.body
        message.edited_at = datetime.now(UTC)
        db.commit()
    return message_out(message, found)


@router.delete("/messages/{message_id}", responses=errors(401, 403, 404))
def delete_message(message_id: uuid.UUID, auth: CurrentAuth, db: DB) -> MessageOut:
    """Delete a message (its author; in a group's chat, also a moderator). It
    stays in its place as "Message deleted", with its words and reactions gone."""
    message, found = _message(db, message_id, auth.account.id)
    if message.deleted_at is None:
        require(found.message_allowed(message).delete, CANT_DELETE)
        message.deleted_at = datetime.now(UTC)
        message.body = ""
        message.reactions.clear()
        db.commit()
    return message_out(message, found)


@router.put("/messages/{message_id}/reactions", responses=errors(400, 401, 404))
def react(message_id: uuid.UUID, body: ReactionIn, auth: CurrentAuth, db: DB) -> MessageOut:
    """Add your 👍 ❤️ 😂 or 🎉 to a message, or take it back."""
    message, found = _message(db, message_id, auth.account.id)
    if message.deleted_at is not None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=GONE)
    mine = db.get(MessageReaction, (message.id, found.me, body.emoji.value))
    if body.on and mine is None:
        message.reactions.append(
            MessageReaction(message_id=message.id, account_id=found.me, emoji=body.emoji.value)
        )
    elif not body.on and mine is not None:
        message.reactions.remove(mine)
    db.commit()
    return message_out(message, found)


# ─── Blocking ────────────────────────────────────────────────────────────────


def _blocks(db: Session, me: uuid.UUID) -> BlocksOut:
    rows = db.scalars(select(Block).where(Block.account_id == me)).unique()
    people = sorted((Person.model_validate(r.blocked) for r in rows), key=lambda p: p.name.lower())
    return BlocksOut(people=people)


@router.get("/me/blocks", responses=errors(401))
def blocks(auth: CurrentAuth, db: DB) -> BlocksOut:
    """Who you blocked."""
    return _blocks(db, auth.account.id)


@router.put("/me/blocks/{account_id}", responses=errors(400, 401, 404))
def block(account_id: uuid.UUID, body: BlockIn, auth: CurrentAuth, db: DB) -> BlocksOut:
    """Block someone, or unblock them. They aren't told. Your direct
    conversation with them is hidden from you, neither of you can send in it,
    and neither of you gets pushes from the other's messages."""
    me = auth.account.id
    if account_id == me:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=NOT_YOURSELF)
    if db.get(Account, account_id) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_ONE)
    row = db.get(Block, (me, account_id))
    if body.blocked and row is None:
        db.add(Block(account_id=me, blocked_id=account_id))
    elif not body.blocked and row is not None:
        db.delete(row)
    db.commit()
    return _blocks(db, me)
