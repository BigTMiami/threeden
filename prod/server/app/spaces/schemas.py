"""What the API sends and takes about spaces, their members, and joining them."""

import uuid
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Role(StrEnum):
    owner = "owner"
    admin = "admin"
    member = "member"


class SpaceKind(StrEnum):
    group = "group"
    personal = "personal"
    blog = "blog"


class SpaceVisibility(StrEnum):
    private = "private"
    public = "public"


class Joining(StrEnum):
    """How people join (the prototype's JOINING_OPTIONS)."""

    open = "open"  # anyone can join, right away
    request = "request"  # people ask; an admin says yes
    invite = "invite"  # any member can share the invite link
    admins = "admins"  # only admins bring people in


class InviteExpiry(StrEnum):
    """How long a new invite link works."""

    never = "never"
    day = "1d"
    week = "7d"
    month = "30d"


class Person(BaseModel):
    """Someone, as others see them."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    username: str


class SpaceBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    slug: str | None
    kind: SpaceKind
    name: str
    visibility: SpaceVisibility


class Allowed(BaseModel):
    """What you may do in this group (the server's checks, so apps needn't
    repeat the permission table)."""

    edit_details: bool = Field(description="Name, description, who can see it, how people join")
    manage_members: bool = Field(description="Invite links, join requests, removing members")
    manage_roles: bool = Field(description="Make people admins or members; the permission table")
    share_invite: bool = Field(description="See and share the invite link")
    create_events: bool = Field(description="Add events and entries to the calendar")
    edit_homepage: bool = Field(
        default=False, description="Change the group's page: make, rename and delete task lists"
    )
    delete: bool = Field(description="Delete the group, or hand it to someone else")


class SpaceOut(SpaceBrief):
    """A group: one of yours, or a public one you're looking at."""

    description: str
    role: Role | None = Field(description="Yours; empty if you're not in it")
    member_count: int
    joining: Joining
    invite_expiry: InviteExpiry
    permissions: dict[str, Role] = Field(
        description="Only the permissions this group changed: {permission id: lowest role}"
    )
    version: int = Field(description="Send it back when saving, to find out if someone saved first")
    requested: bool = Field(description="You've asked to join and are waiting")
    muted: bool = Field(default=False, description="You muted it: no notifications of new events")
    allowed: Allowed


def _clean_name(value: str | None) -> str | None:
    if value is None:
        return None
    value = " ".join(value.split())
    if not value:
        raise ValueError("Give the group a name.")
    return value


class SpaceIn(BaseModel):
    """A new group."""

    name: str = Field(max_length=100)
    description: str = Field(default="", max_length=2000)
    visibility: SpaceVisibility = SpaceVisibility.private
    joining: Joining = Joining.invite

    _name = field_validator("name")(_clean_name)


class SpaceChanges(BaseModel):
    """Only the fields to change. `permissions` replaces the group's changes to
    the permission table (admins and the owner)."""

    name: str | None = Field(default=None, max_length=100)
    description: str | None = Field(default=None, max_length=2000)
    visibility: SpaceVisibility | None = None
    joining: Joining | None = None
    invite_expiry: InviteExpiry | None = None
    permissions: dict[str, Role] | None = None
    version: int | None = Field(
        default=None, description="The version you were looking at: 409 if it's changed since"
    )

    _name = field_validator("name")(_clean_name)


class InviteOut(BaseModel):
    """A group's invite link: `<site>/#join-<code>` on the web,
    `threeden://join/<code>` in the app."""

    code: str
    created_at: datetime
    expires_at: datetime | None = Field(description="Empty: it doesn't expire")
    created_by: Person | None


class InviteState(BaseModel):
    invite: InviteOut | None = Field(description="Empty: the link is off, or expired")


class InvitePreview(BaseModel):
    """What an invite link is for, before you join."""

    space: SpaceBrief
    description: str
    member_count: int
    invited_by: Person | None
    expires_at: datetime | None
    role: Role | None = Field(description="Yours, if you're in the group already")


class JoinRequestOut(BaseModel):
    account: Person
    created_at: datetime


class RoleIn(BaseModel):
    role: Role = Field(description="admin or member (to make someone the owner, hand it over)")


class OwnerIn(BaseModel):
    account_id: uuid.UUID = Field(description="Who becomes the owner; you become an admin")


class AuditOut(BaseModel):
    """One change in the group's history."""

    id: uuid.UUID
    action: str
    text: str = Field(description='Ready to show: "Maya made Leo an admin"')
    actor: Person | None
    target: Person | None
    details: dict[str, Any]
    created_at: datetime


class MemberOut(BaseModel):
    account: Person
    role: Role
    joined_at: datetime


class ErrorOut(BaseModel):
    """Every refusal: a sentence to show the person."""

    detail: str


def errors(*codes: int) -> dict[int | str, dict]:
    """OpenAPI `responses` for these error codes, so generated clients can read them."""
    return {code: {"model": ErrorOut} for code in codes}
