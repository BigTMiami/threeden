"""Getting into a group: its invite link, opening one, joining a public group
or asking to, and admins answering those requests."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.routes import client_ip
from app.auth.sessions import CurrentAuth, MaybeAuth
from app.core import ratelimit
from app.core.db import get_db
from app.spaces import audit
from app.spaces.access import (
    add_member,
    can,
    can_share_invite,
    live_invite,
    member_count,
    new_invite,
    refuse,
    require,
    role_in,
    space_for,
    space_out,
    turn_off_invite,
)
from app.spaces.models import Invite, JoinRequest, Space
from app.spaces.schemas import (
    InviteOut,
    InvitePreview,
    InviteState,
    JoinRequestOut,
    Person,
    Role,
    SpaceBrief,
    SpaceOut,
    errors,
)

router = APIRouter(prefix="/api/v1", tags=["spaces"])

DB = Annotated[Session, Depends(get_db)]

BAD_LINK = (
    "This invite link doesn’t work. It may have expired or been turned off; ask for a new one."
)
CANT_MANAGE = "You can’t manage who’s in this group."
NO_REQUEST = "They haven’t asked to join."


def _invite_out(invite: Invite) -> InviteOut:
    return InviteOut(
        code=invite.code,
        created_at=invite.created_at,
        expires_at=invite.expires_at,
        created_by=Person.model_validate(invite.creator) if invite.creator else None,
    )


# ─── A group's invite link ─────────────────────────────────────────────────


@router.get("/spaces/{space_id}/invite", responses=errors(401, 403, 404))
def read_invite(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> InviteState:
    """The group's working invite link (empty if it's off or expired).

    Every member of an invite-only group may share it; otherwise those who
    manage members (`manageMembers`)."""
    space, role = space_for(db, space_id, auth.account.id)
    require(can_share_invite(space, role), "Only admins share this group’s invite link.")
    invite = live_invite(db, space.id)
    return InviteState(invite=_invite_out(invite) if invite else None)


@router.post("/spaces/{space_id}/invite", responses=errors(401, 403, 404))
def reset_invite(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> InviteOut:
    """A new invite link; the old one stops working (`manageMembers`)."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    require(can(space, role, "manageMembers"), CANT_MANAGE)
    invite = new_invite(db, space, me)
    audit.record(db, space, me, "invite_link_reset")
    db.commit()
    db.refresh(invite)
    return _invite_out(invite)


@router.delete(
    "/spaces/{space_id}/invite",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404),
)
def turn_off_invite_link(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Turn the invite link off (`manageMembers`)."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    require(can(space, role, "manageMembers"), CANT_MANAGE)
    if turn_off_invite(db, space.id):
        audit.record(db, space, me, "invite_link_turned_off")
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─── Opening an invite link ────────────────────────────────────────────────


def _invite_by_code(db: Session, request: Request, code: str) -> tuple[Invite, Space]:
    ratelimit.invites_by_ip.hit(client_ip(request))
    invite = db.scalar(select(Invite).where(Invite.code == code.strip().lower()))
    if invite is None or live_invite(db, invite.space_id) is not invite:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=BAD_LINK)
    space = db.get(Space, invite.space_id)
    assert space is not None
    return invite, space


@router.get("/invites/{code}", responses=errors(404, 429))
def preview_invite(code: str, request: Request, auth: MaybeAuth, db: DB) -> InvitePreview:
    """What an invite link is for, before joining. Anyone with the link may
    look, even signed out. 404 if it's wrong, expired, or turned off."""
    invite, space = _invite_by_code(db, request, code)
    role = role_in(db, space.id, auth.account.id if auth else None)
    return InvitePreview(
        space=SpaceBrief.model_validate(space),
        description=space.description,
        member_count=member_count(db, space.id),
        invited_by=Person.model_validate(invite.creator) if invite.creator else None,
        expires_at=invite.expires_at,
        role=Role(role) if role else None,
    )


@router.post("/invites/{code}/accept", responses=errors(401, 404, 429))
def accept_invite(code: str, request: Request, auth: CurrentAuth, db: DB) -> SpaceOut:
    """Join the group as a member. If you're in it already, nothing changes."""
    me = auth.account.id
    _, space = _invite_by_code(db, request, code)
    add_member(db, space, me)
    db.commit()
    return space_out(db, space, role_in(db, space.id, me), me)


# ─── Joining a public group, or asking to ──────────────────────────────────


@router.post("/spaces/{space_id}/join", responses=errors(401, 403, 404))
def join_space(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> SpaceOut:
    """Join a public group that's open to join, or ask to join one that asks
    (`requested` is then true). A private group is joined by invite link."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    if role is None:
        if space.visibility != "public":
            # space_for already hides private groups from outsiders; a member
            # of a private group is in it already.
            raise refuse("This group is joined by invite link.")
        match space.joining:
            case "open":
                add_member(db, space, me)
                role = "member"
            case "request":
                if db.get(JoinRequest, (space.id, me)) is None:
                    db.add(JoinRequest(space_id=space.id, account_id=me))
            case "invite":
                raise refuse("This group is joined by invite. Ask a member for the link.")
            case _:
                raise refuse("Only this group’s admins add people to it.")
        db.commit()
    return space_out(db, space, role, me)


@router.delete(
    "/spaces/{space_id}/join", status_code=status.HTTP_204_NO_CONTENT, responses=errors(401, 404)
)
def withdraw_request(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Take back your request to join."""
    me = auth.account.id
    space, _ = space_for(db, space_id, me)
    found = db.get(JoinRequest, (space.id, me))
    if found is not None:
        db.delete(found)
        db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/spaces/{space_id}/join-requests", responses=errors(401, 403, 404))
def join_requests(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> list[JoinRequestOut]:
    """Who's asking to join, oldest first (`manageMembers`)."""
    space, role = space_for(db, space_id, auth.account.id)
    require(can(space, role, "manageMembers"), CANT_MANAGE)
    found = db.scalars(
        select(JoinRequest).where(JoinRequest.space_id == space.id).order_by(JoinRequest.created_at)
    ).all()
    return [
        JoinRequestOut(account=Person.model_validate(r.account), created_at=r.created_at)
        for r in found
    ]


@router.post(
    "/spaces/{space_id}/join-requests/{account_id}/accept", responses=errors(401, 403, 404)
)
def accept_join_request(
    space_id: uuid.UUID, account_id: uuid.UUID, auth: CurrentAuth, db: DB
) -> SpaceOut:
    """Say yes: they become a member (`manageMembers`)."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    require(can(space, role, "manageMembers"), CANT_MANAGE)
    if db.get(JoinRequest, (space.id, account_id)) is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_REQUEST)
    add_member(db, space, account_id)
    db.commit()
    return space_out(db, space, role, me)


@router.delete(
    "/spaces/{space_id}/join-requests/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404),
)
def decline_join_request(
    space_id: uuid.UUID, account_id: uuid.UUID, auth: CurrentAuth, db: DB
) -> Response:
    """Say no (`manageMembers`)."""
    space, role = space_for(db, space_id, auth.account.id, lock=True)
    require(can(space, role, "manageMembers"), CANT_MANAGE)
    found = db.get(JoinRequest, (space.id, account_id))
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_REQUEST)
    db.delete(found)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
