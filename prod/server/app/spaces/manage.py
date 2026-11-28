"""Making a group, changing its settings, its members' roles, handing it over,
and deleting it. The rules are the prototype's (web/js/state/permissions.js),
enforced here; dev_plan_2.md's Cycle 6 note has the table."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.sessions import CurrentAuth, MaybeAuth
from app.core.db import get_db
from app.spaces import audit, permissions
from app.spaces.access import (
    add_member,
    admin_or_above,
    can,
    live_invite,
    new_invite,
    refuse,
    require,
    space_for,
    space_out,
)
from app.spaces.models import AuditEntry, Membership, Space
from app.spaces.schemas import (
    AuditOut,
    OwnerIn,
    Person,
    Role,
    RoleIn,
    SpaceChanges,
    SpaceIn,
    SpaceOut,
    errors,
)

router = APIRouter(prefix="/api/v1/spaces", tags=["spaces"])

DB = Annotated[Session, Depends(get_db)]

CHANGED = (
    "Someone else changed this group’s settings since you opened them. "
    "Have a look, then save again."
)
NOT_A_MEMBER = "They’re not in this group."
OWNER_STAYS = "The owner can’t leave. Hand the group to someone else first, or delete it."
AUDIT_LIMIT = 100


@router.post("", status_code=status.HTTP_201_CREATED, responses=errors(401, 422))
def create_space(body: SpaceIn, auth: CurrentAuth, db: DB) -> SpaceOut:
    """Make a group. You're its owner; it starts with an invite link."""
    space = Space(
        kind="group",
        name=body.name,
        description=body.description.strip(),
        visibility=body.visibility,
        joining=body.joining,
    )
    db.add(space)
    db.flush()
    add_member(db, space, auth.account.id, "owner")
    new_invite(db, space, auth.account.id)
    db.commit()
    return space_out(db, space, "owner", auth.account.id)


@router.get("/{space_id}", responses=errors(404))
def read_space(space_id: uuid.UUID, auth: MaybeAuth, db: DB) -> SpaceOut:
    """One group, with your role in it (empty if you're not in it).

    Members see their groups; anyone, even signed out, sees a public group's
    name and description. A private group is 404 to everyone else.
    """
    account_id = auth.account.id if auth else None
    space, role = space_for(db, space_id, account_id)
    return space_out(db, space, role, account_id)


@router.patch("/{space_id}", responses=errors(400, 401, 403, 404, 409))
def update_space(space_id: uuid.UUID, body: SpaceChanges, auth: CurrentAuth, db: DB) -> SpaceOut:
    """Change the name, description, who can see it, how people join, how long
    invite links last (`editDetails`), or the permission table (admins and the
    owner). 409 if `version` is out of date."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    if role is None:
        raise refuse("Only members can change a group.")
    if body.version is not None and body.version != space.version:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=CHANGED)

    fields = body.model_dump(exclude_unset=True, exclude={"version", "permissions"})
    if fields:
        require(can(space, role, "editDetails"), "You can’t change this group’s details.")
    access: dict[str, dict[str, str]] = {}
    for field, value in fields.items():
        if value is None:
            continue
        value = value.strip() if field == "description" else str(value)
        old = getattr(space, field)
        if old != value:
            setattr(space, field, value)
            if field in ("visibility", "joining", "invite_expiry"):
                access[field] = {"from": old, "to": value}
    if access:
        audit.record(db, space, me, "access_changed", details=access)
    if access.get("joining", {}).get("to") == "invite" and live_invite(db, space.id) is None:
        new_invite(db, space, me)  # as in the prototype: invite only comes with a link

    if body.permissions is not None:
        require(admin_or_above(space, role), "Only admins and the owner change the permissions.")
        _set_permissions(db, space, me, {k: str(v) for k, v in body.permissions.items()})

    if db.is_modified(space):
        space.version += 1
    db.commit()
    return space_out(db, space, role, me)


def _set_permissions(db: Session, space: Space, me: uuid.UUID, wanted: dict[str, str]) -> None:
    """Replace the group's changes to the permission table, keeping only real changes."""
    known = {p["id"]: p["defaultRole"] for p in permissions.table()["permissions"]}
    unknown = sorted(set(wanted) - set(known))
    if unknown:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, detail=f"There’s no permission called {unknown[0]}."
        )
    current = space.permissions or {}
    changes = {k: v for k, v in wanted.items() if v != known[k]}
    for permission_id, default in known.items():
        before, after = current.get(permission_id, default), changes.get(permission_id, default)
        if before != after:
            audit.record(
                db,
                space,
                me,
                "permission_changed",
                details={"permission": permission_id, "from": before, "to": after},
            )
    if changes != current:
        space.permissions = changes


@router.delete(
    "/{space_id}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(401, 403, 404)
)
def delete_space(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Delete the group, with its events and invite links (the owner only)."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    require(role == "owner", "Only the owner can delete the group.")
    audit.record(db, space, me, "group_deleted")
    db.delete(space)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─── Members ───────────────────────────────────────────────────────────────


def _membership(db: Session, space_id: uuid.UUID, account_id: uuid.UUID) -> Membership:
    found = db.get(Membership, (space_id, account_id))
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=NOT_A_MEMBER)
    return found


@router.patch("/{space_id}/members/{account_id}", responses=errors(400, 401, 403, 404))
def change_role(
    space_id: uuid.UUID, account_id: uuid.UUID, body: RoleIn, auth: CurrentAuth, db: DB
) -> SpaceOut:
    """Make someone an admin or a member. Admins and the owner can; nobody
    changes the owner's role (hand the group over instead) or their own."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    require(admin_or_above(space, role), "Only admins and the owner change roles.")
    if body.role == Role.owner:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            detail="To make someone the owner, hand the group over to them.",
        )
    target = _membership(db, space.id, account_id)
    require(target.role != "owner", "Nobody can change the owner’s role.")
    require(account_id != me, "You can’t change your own role.")
    if target.role != body.role:
        audit.record(
            db,
            space,
            me,
            "role_changed",
            target_id=account_id,
            details={"from": target.role, "to": str(body.role)},
        )
        target.role = body.role
    db.commit()
    return space_out(db, space, role, me)


@router.delete(
    "/{space_id}/members/{account_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    responses=errors(401, 403, 404, 409),
)
def remove_member(
    space_id: uuid.UUID, account_id: uuid.UUID, auth: CurrentAuth, db: DB
) -> Response:
    """Remove someone (`manageMembers`; never the owner, and members can't
    remove admins), or, with your own id, leave the group."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    if role is None:
        raise refuse("Only members can do that.")
    target = _membership(db, space.id, account_id)
    if account_id == me:
        if role == "owner":
            raise HTTPException(status.HTTP_409_CONFLICT, detail=OWNER_STAYS)
    else:
        require(can(space, role, "manageMembers"), "You can’t remove people from this group.")
        require(target.role != "owner", "Nobody can remove the owner.")
        require(
            target.role != "admin" or admin_or_above(space, role),
            "Only admins and the owner can remove an admin.",
        )
        audit.record(db, space, me, "member_removed", target_id=account_id)
    db.delete(target)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{space_id}/owner", responses=errors(400, 401, 403, 404))
def transfer_ownership(space_id: uuid.UUID, body: OwnerIn, auth: CurrentAuth, db: DB) -> SpaceOut:
    """Hand the group to another member (the owner only); you become an admin."""
    me = auth.account.id
    space, role = space_for(db, space_id, me, lock=True)
    require(role == "owner", "Only the owner can hand the group over.")
    if body.account_id == me:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="It’s yours already.")
    target = _membership(db, space.id, body.account_id)
    mine = _membership(db, space.id, me)
    mine.role = "admin"
    db.flush()  # one owner at a time
    target.role = "owner"
    audit.record(db, space, me, "ownership_transferred", target_id=body.account_id)
    db.commit()
    return space_out(db, space, "admin", me)


@router.get("/{space_id}/audit", responses=errors(401, 403, 404))
def space_audit(space_id: uuid.UUID, auth: CurrentAuth, db: DB) -> list[AuditOut]:
    """The group's last 100 sensitive changes, newest first (admins and the owner)."""
    space, role = space_for(db, space_id, auth.account.id)
    require(admin_or_above(space, role), "Only admins and the owner see the group’s history.")
    entries = db.scalars(
        select(AuditEntry)
        .where(AuditEntry.space_id == space.id)
        .order_by(AuditEntry.created_at.desc(), AuditEntry.id.desc())
        .limit(AUDIT_LIMIT)
    ).all()
    return [
        AuditOut(
            id=e.id,
            action=e.action,
            text=audit.sentence(e),
            actor=Person.model_validate(e.actor) if e.actor else None,
            target=Person.model_validate(e.target) if e.target else None,
            details=e.details,
            created_at=e.created_at,
        )
        for e in entries
    ]
