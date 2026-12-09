"""What the Messages endpoints take and give back (Cycle 14)."""

import uuid
from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, Field, field_validator

from app.spaces.schemas import Person, SpaceBrief

MAX_TEXT = 4_000
MAX_PEOPLE = 20  # in a small conversation, counting you
PAGE = 50
HOME_PAGE = 20  # group messages on Home (Cycle 16)


class ConversationKind(StrEnum):
    direct = "direct"  # two people
    small = "small"  # a few people someone picked
    group = "group"  # a group's Chat module: everyone in the group


class Reaction(StrEnum):
    thumbs_up = "👍"
    heart = "❤️"
    laugh = "😂"
    party = "🎉"


def _trim(value: str) -> str:
    return value.strip()


class ConversationIn(BaseModel):
    """One person starts (or opens) a direct conversation; two or more start a small one."""

    id: uuid.UUID | None = Field(
        default=None, description="Made by the app (sending it again doesn't make a second one)"
    )
    people: list[uuid.UUID] = Field(
        min_length=1, max_length=MAX_PEOPLE - 1, description="Everyone but you"
    )
    name: str = Field(default="", max_length=100, description="Small conversations only")

    _trim = field_validator("name")(_trim)


class ConversationChanges(BaseModel):
    name: str = Field(max_length=100)

    _trim = field_validator("name")(_trim)


class MessageIn(BaseModel):
    id: uuid.UUID | None = Field(default=None, description="Made by the app")
    body: str = Field(min_length=1, max_length=MAX_TEXT)
    reply_to_id: uuid.UUID | None = Field(default=None, description="The message it quotes")

    _trim = field_validator("body")(_trim)


class MessageChanges(BaseModel):
    body: str = Field(min_length=1, max_length=MAX_TEXT)

    _trim = field_validator("body")(_trim)


class ReactionIn(BaseModel):
    emoji: Reaction
    on: bool = Field(description="True adds your reaction; false takes it back")


class ReadIn(BaseModel):
    up_to: uuid.UUID = Field(description="The newest message you've seen")


class BlockIn(BaseModel):
    blocked: bool


class HomeIn(BaseModel):
    shown: bool = Field(description="False hides this group's chat from your Home")


class Quote(BaseModel):
    """The message a reply quotes, cut short."""

    id: uuid.UUID
    author: Person | None
    body: str = Field(description="Its first 200 characters; empty if it was deleted")
    deleted: bool


class ReactionOut(BaseModel):
    emoji: Reaction
    people: list[uuid.UUID] = Field(description="Who reacted, first first")


class MessageAllowed(BaseModel):
    edit: bool = Field(description="Its author")
    delete: bool = Field(description="Its author; in a group's chat, also a moderator")


class MessageOut(BaseModel):
    id: uuid.UUID
    conversation_id: uuid.UUID
    author: Person | None
    body: str = Field(description="Empty once deleted")
    reply_to: Quote | None
    created_at: datetime
    edited_at: datetime | None
    deleted: bool
    reactions: list[ReactionOut]
    allowed: MessageAllowed


class ConversationAllowed(BaseModel):
    send: bool = Field(
        description="False in a direct conversation where either of you blocked the other"
    )
    rename: bool = Field(description="Small conversations")
    leave: bool = Field(description="Small conversations")


class ConversationBrief(BaseModel):
    """A conversation in the list."""

    id: uuid.UUID
    kind: ConversationKind
    name: str = Field(description="Small conversations: its name, if it has one")
    space: SpaceBrief | None = Field(description="A group's chat: its group")
    module_id: str | None = Field(description="A group's chat: its Chat module")
    people: list[Person] = Field(
        description="Who's in it, you included (empty for a group's chat: its group's members are)"
    )
    created_at: datetime
    last_message: MessageOut | None
    unread: int = Field(description="Messages from others since you last read it")
    read_at: datetime | None = Field(description="How far you've read")
    blocked_by_me: bool = Field(description="A direct conversation with someone you blocked")
    on_home: bool = Field(
        description="A group's chat: shown on your Home (you can hide it). False for the others"
    )
    allowed: ConversationAllowed


class ConversationOut(ConversationBrief):
    """A conversation with its newest messages."""

    messages: list[MessageOut] = Field(description=f"The newest {PAGE}, oldest first")
    more: bool = Field(description="There are earlier messages (ask with `before`)")


class ConversationList(BaseModel):
    conversations: list[ConversationBrief] = Field(description="The newest message first")
    unread: int = Field(description="Unread messages in all of them (the Messages tab's number)")


class MessagePage(BaseModel):
    messages: list[MessageOut] = Field(description="Oldest first")
    more: bool = Field(description="There are earlier ones still")


class ReadOut(BaseModel):
    unread: int = Field(description="Still unread in this conversation")
    total: int = Field(description="Unread in all your conversations")


class BlocksOut(BaseModel):
    people: list[Person] = Field(description="Who you blocked")


class HomeMessage(MessageOut):
    """A message from one of your groups' chats, for Home (Cycle 16)."""

    space: SpaceBrief = Field(description="Its group")
    module_id: str = Field(description="Its group's Chat module")
    unread: bool = Field(description="From someone else, and you haven't read it yet")


class HomeMessages(BaseModel):
    messages: list[HomeMessage] = Field(
        description=f"The newest {HOME_PAGE}, newest first, from the group chats on your Home"
    )
    more: bool = Field(description="There are earlier ones (ask with `before`)")
