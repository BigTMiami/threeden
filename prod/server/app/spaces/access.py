"""Finding a space for someone, their role in it, and what they may do there.

Every space endpoint goes through `space_for`: a private space is 404 to
anyone not in it, as if it didn't exist (architecture.md §8.2).
"""

import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.pages.models import Page
from app.spaces import permissions
from app.spaces.models import Invite, JoinRequest, Membership, Space, SpaceInvitation
from app.spaces.schemas import (
    Allowed,
    Cover,
    InviteExpiry,
    Joining,
    Role,
    SpaceKind,
    SpaceOut,
    SpaceVisibility,
)

NOT_FOUND = "There’s no such group, or it’s private."
BAD_LINK = (
    "This invite link doesn’t work. It may have expired or been turned off; ask for a new one."
)

# Invite codes: no 0/o, 1/l/i, so they survive being read aloud or typed.
CODE_ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"
CODE_LENGTH = 12
EXPIRY = {
    "never": None,
    "1d": timedelta(days=1),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
}


def role_in(db: Session, space_id: uuid.UUID, account_id: uuid.UUID | None) -> str | None:
    if account_id is None:
        return None
    return db.scalar(
        select(Membership.role).where(
            Membership.space_id == space_id, Membership.account_id == account_id
        )
    )


def space_for(
    db: Session, space_id: uuid.UUID, account_id: uuid.UUID | None, *, lock: bool = False
) -> tuple[Space, str | None]:
    """The space and the person's role in it. A private space is 404 to outsiders.

    `lock` holds the space's row until the transaction ends, so two saves of
    its settings or members take turns.
    """
    query = select(Space).where(Space.id == space_id)
    if lock:
        query = query.with_for_update()
    space = db.scalar(query)
    role = role_in(db, space_id, account_id) if space else None
    if space is None or (space.visibility == "private" and role is None):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_FOUND)
    return space, role


def can(space: Space, role: str | None, permission_id: str) -> bool:
    return permissions.can(space.kind, space.permissions, role, permission_id)


def admin_or_above(space: Space, role: str | None) -> bool:
    """The prototype's canManageRoles: roles, the permission table, the audit log."""
    return permissions.at_least(permissions.effective_role(space.kind, role), "admin")


def can_share_invite(space: Space, role: str | None) -> bool:
    """Any member in an invite-only group; otherwise those who manage members."""
    if role is None:
        return False
    return space.joining == "invite" or can(space, role, "manageMembers")


def refuse(detail: str, code: int = status.HTTP_403_FORBIDDEN) -> HTTPException:
    return HTTPException(code, detail=detail)


def require(allowed: bool, detail: str) -> None:
    if not allowed:
        raise refuse(detail)


def member_count(db: Session, space_id: uuid.UUID) -> int:
    return db.scalar(select(func.count()).where(Membership.space_id == space_id)) or 0


def space_out(
    db: Session, space: Space, role: str | None, account_id: uuid.UUID | None
) -> SpaceOut:
    requested = (
        account_id is not None
        and role is None
        and db.get(JoinRequest, (space.id, account_id)) is not None
    )
    membership = db.get(Membership, (space.id, account_id)) if role and account_id else None
    return SpaceOut(
        id=space.id,
        slug=space.slug,
        kind=SpaceKind(space.kind),
        name=space.name,
        visibility=SpaceVisibility(space.visibility),
        description=space.description,
        role=Role(role) if role else None,
        member_count=member_count(db, space.id),
        joining=Joining(space.joining),
        invite_expiry=InviteExpiry(space.invite_expiry),
        permissions={k: Role(v) for k, v in (space.permissions or {}).items()},
        version=space.version,
        requested=requested,
        muted=membership.muted if membership else False,
        allowed=Allowed(
            edit_details=can(space, role, "editDetails"),
            manage_members=can(space, role, "manageMembers"),
            manage_roles=admin_or_above(space, role),
            share_invite=can_share_invite(space, role),
            create_events=can(space, role, "createEvents"),
            edit_homepage=can(space, role, "editHomepage"),
            customize_appearance=can(space, role, "customizeAppearance"),
            delete=role == "owner",
        ),
        cover=cover_of(db, space.id) if role else Cover(),
    )


def cover_of(db: Session, space_id: uuid.UUID) -> Cover:
    """The group's cover (none until its page is made)."""
    saved = db.scalar(select(Page.cover).where(Page.space_id == space_id))
    return Cover(**saved) if saved else Cover()


# ─── Invite links ──────────────────────────────────────────────────────────


def live_invite(db: Session, space_id: uuid.UUID) -> Invite | None:
    """The group's working link: not turned off, not expired."""
    invite = db.scalar(
        select(Invite).where(Invite.space_id == space_id, Invite.revoked_at.is_(None))
    )
    if invite is None or (invite.expires_at and invite.expires_at <= datetime.now(UTC)):
        return None
    return invite


def invite_by_code(db: Session, code: str) -> Invite | None:
    """The invite a link's code is for, if it still works (any capitals)."""
    invite = db.scalar(select(Invite).where(Invite.code == code.strip().lower()))
    if invite is None or live_invite(db, invite.space_id) is not invite:
        return None
    return invite


def turn_off_invite(db: Session, space_id: uuid.UUID) -> bool:
    """Stop the current link (expired or not). True if there was one."""
    invite = db.scalar(
        select(Invite).where(Invite.space_id == space_id, Invite.revoked_at.is_(None))
    )
    if invite is None:
        return False
    invite.revoked_at = datetime.now(UTC)
    db.flush()  # before a new one: one live link per group
    return True


def new_invite(db: Session, space: Space, created_by: uuid.UUID | None) -> Invite:
    """A fresh link for the group; the old one stops working."""
    turn_off_invite(db, space.id)
    expiry = EXPIRY[space.invite_expiry]
    invite = Invite(
        space_id=space.id,
        code="".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH)),
        created_by=created_by,
        expires_at=datetime.now(UTC) + expiry if expiry else None,
    )
    db.add(invite)
    db.flush()
    return invite


def add_member(db: Session, space: Space, account_id: uuid.UUID, role: str = "member") -> None:
    """Make someone a member (if they aren't already) and clear their
    request and their invitation."""
    if role_in(db, space.id, account_id) is None:
        db.add(Membership(space_id=space.id, account_id=account_id, role=role))
    for waiting in (
        db.get(JoinRequest, (space.id, account_id)),
        db.get(SpaceInvitation, (space.id, account_id)),
    ):
        if waiting is not None:
            db.delete(waiting)
    db.flush()
