"""Inviting people who are already on 3den to a group (Cycle 17).

    GET    /spaces/{id}/invitations                 who's invited and hasn't answered (share_invite)
    POST   /spaces/{id}/invitations                 invite someone, by username or id (share_invite)
    DELETE /spaces/{id}/invitations/{account}       cancel (whoever sent it, or manageMembers)
    GET    /spaces/{id}/people-to-invite            people from your other groups, not in this one
    GET    /me/invitations                          your invitations
    POST   /me/invitations/{space}/accept           say yes: you're in the group
    DELETE /me/invitations/{space}                  say no (whoever invited you isn't told)

The person has to say yes before they're in the group, as in the
prototype's invite-only groups. Who can invite is who can share the invite
link (access.can_share_invite). docs/dev_plan_3.md, Cycle 17's design note.
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.accounts.rules import normalize_username
from app.auth.sessions import CurrentAuth
from app.chat.people import blocked_with
from app.core import ratelimit
from app.core.db import get_db
from app.notifications import notify
from app.spaces.access import (
    add_member,
    can,
    can_share_invite,
    cover_of,
    member_count,
    refuse,
    require,
    role_in,
    space_for,
    space_out,
)
from app.spaces.models import Membership, Space, SpaceInvitation
from app.spaces.schemas import (
    InvitationIn,
    InvitationOut,
    MyInvitation,
    Person,
    SpaceBrief,
    SpaceOut,
    errors,
)

router = APIRouter(prefix="/api/v1", tags=["spaces"])

DB = Annotated[Session, Depends(get_db)]

CANT_INVITE = "You can’t invite people to this group."
CANT_CANCEL = "Only the person who sent it, or someone who manages members, can cancel it."
NO_ONE = "There’s no one on 3den with that username."
SAY_WHO = "Say who to invite."
IN_ALREADY = "{name} is in the group already."
INVITED_ALREADY = "{name} is invited already."
NO_INVITATION = "There’s no invitation for that group. It may have been cancelled."
NOT_INVITED = "They aren’t invited."
GROUPS_ONLY = "Only a group can have people invited to it."

# The most people-to-invite sends.
SUGGESTIONS = 200


def _invitation_out(invitation: SpaceInvitation) -> InvitationOut:
    return InvitationOut(
        account=Person.model_validate(invitation.account),
        invited_by=Person.model_validate(invitation.inviter) if invitation.inviter else None,
        created_at=invitation.created_at,
    )


def _inviter_space(db: Session, space_id: uuid.UUID, me: uuid.UUID) -> tuple[Space, str]:
    """The group, if you may invite people to it."""
    space, role = space_for(db, space_id, me)
    require(can_share_invite(space, role), CANT_INVITE)
    if space.kind != "group":
        raise refuse(GROUPS_ONLY, status.HTTP_400_BAD_REQUEST)
    return space, role  # type: ignore[return-value]


def _waiting(db: Session, space_id: uuid.UUID) -> list[InvitationOut]:
    rows = db.scalars(
        select(SpaceInvitation)
        .where(SpaceInvitation.space_id == space_id)
        .order_by(SpaceInvitation.created_at)
    )
    return [_invitation_out(row) for row in rows]


# ─── A group's invitations ─────────────────────────────────────────────────


@router.get("/spaces/{space_id}/invitations", responses=errors(401, 403, 404))
def invitations(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> list[InvitationOut]:
    """Who's been invited and hasn't answered yet, oldest first."""
    space, _ = _inviter_space(db, space_id, auth.account.id)
    return _waiting(db, space.id)


@router.post(
    "/spaces/{space_id}/invitations",
    status_code=status.HTTP_201_CREATED,
    responses=errors(400, 401, 403, 404, 429),
)
def invite(space_id: uuid.UUID, body: InvitationIn, auth: CurrentAuth, db: DB) -> InvitationOut:
    """Invite someone who's already on 3den. They get a notification, and
    are in the group once they say yes. Someone who blocked you, or whom
    you blocked, gets the same answer as a username nobody has."""
    me = auth.account
    space, _ = _inviter_space(db, space_id, me.id)
    if body.account_id is not None:
        account = db.get(Account, body.account_id)
    elif body.username and body.username.strip():
        ratelimit.lookups_by_account.hit(str(me.id))
        wanted = normalize_username(body.username)
        account = db.scalar(select(Account).where(Account.username == wanted))
    else:
        raise refuse(SAY_WHO, status.HTTP_400_BAD_REQUEST)
    if account is None or account.id in blocked_with(db, me.id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_ONE)
    if role_in(db, space.id, account.id) is not None:
        raise refuse(IN_ALREADY.format(name=account.name), status.HTTP_400_BAD_REQUEST)
    if db.get(SpaceInvitation, (space.id, account.id)) is not None:
        raise refuse(INVITED_ALREADY.format(name=account.name), status.HTTP_400_BAD_REQUEST)
    invitation = SpaceInvitation(space_id=space.id, account_id=account.id, invited_by=me.id)
    db.add(invitation)
    notify.group_invited(db, space, me, account.id)
    db.commit()
    db.refresh(invitation)
    return _invitation_out(invitation)


@router.delete(
    "/spaces/{space_id}/invitations/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404),
)
def cancel_invitation(
    space_id: uuid.UUID, account_id: uuid.UUID, auth: CurrentAuth, db: DB
) -> Response:
    me = auth.account.id
    space, role = space_for(db, space_id, me)
    invitation = db.get(SpaceInvitation, (space.id, account_id)) if role else None
    if invitation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_INVITED)
    require(invitation.invited_by == me or can(space, role, "manageMembers"), CANT_CANCEL)
    db.delete(invitation)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/spaces/{space_id}/people-to-invite", responses=errors(401, 403, 404))
def people_to_invite(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> list[Person]:
    """People in your other groups who aren't in this one, aren't invited
    to it, and haven't blocked you (or been blocked by you), by name."""
    me = auth.account.id
    space, _ = _inviter_space(db, space_id, me)
    my_groups = (
        select(Membership.space_id)
        .join(Space, Space.id == Membership.space_id)
        .where(Membership.account_id == me, Space.kind == "group", Space.id != space.id)
    )
    in_this = select(Membership.account_id).where(Membership.space_id == space.id)
    invited = select(SpaceInvitation.account_id).where(SpaceInvitation.space_id == space.id)
    left_out = blocked_with(db, me) | {me}
    people = db.scalars(
        select(Account)
        .join(Membership, Membership.account_id == Account.id)
        .where(
            Membership.space_id.in_(my_groups),
            Account.id.not_in(in_this),
            Account.id.not_in(invited),
            Account.id.not_in(left_out),
        )
        .distinct()
        .order_by(Account.name, Account.id)
        .limit(SUGGESTIONS)
    )
    return [Person.model_validate(person) for person in people]


# ─── Yours ───────────────────────────────────────────────────────────────────


@router.get("/me/invitations", responses=errors(401))
def my_invitations(auth: CurrentAuth, db: DB) -> list[MyInvitation]:
    """Groups you've been invited to, newest first."""
    rows = db.execute(
        select(SpaceInvitation, Space)
        .join(Space, Space.id == SpaceInvitation.space_id)
        .where(SpaceInvitation.account_id == auth.account.id)
        .order_by(SpaceInvitation.created_at.desc())
    ).all()
    return [
        MyInvitation(
            space=SpaceBrief.model_validate(space),
            description=space.description,
            member_count=member_count(db, space.id),
            cover=cover_of(db, space.id),
            invited_by=Person.model_validate(invitation.inviter) if invitation.inviter else None,
            created_at=invitation.created_at,
        )
        for invitation, space in rows
    ]


def _mine(db: Session, space_id: uuid.UUID, me: uuid.UUID) -> tuple[SpaceInvitation, Space]:
    invitation = db.get(SpaceInvitation, (space_id, me))
    space = db.get(Space, space_id) if invitation else None
    if invitation is None or space is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NO_INVITATION)
    return invitation, space


@router.post("/me/invitations/{space_id}/accept", responses=errors(401, 404))
def accept_invitation(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> SpaceOut:
    """Say yes: you're in the group, as a member."""
    me = auth.account.id
    _, space = _mine(db, space_id, me)
    add_member(db, space, me)  # deletes the invitation too
    db.commit()
    return space_out(db, space, role_in(db, space.id, me), me)


@router.delete(
    "/me/invitations/{space_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 404),
)
def decline_invitation(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Say no. Whoever invited you isn't told."""
    invitation, _ = _mine(db, space_id, auth.account.id)
    db.delete(invitation)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
