"""The admin site's People and Groups pages, and the admin log
(docs/dev_plan_admin.md, "People").

Admins see names, usernames, emails, groups and dates; never messages,
posts or files. Every change goes in the admin log.
"""

import secrets
import uuid
from datetime import UTC, date, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.accounts.deleting import OwnsGroups, delete_account
from app.accounts.making import AccountProblem, make_account
from app.accounts.models import Account
from app.admin.access import CurrentAdmin, log
from app.admin.models import AccountActivity, AdminLogEntry
from app.auth import password_links
from app.auth.models import AuthSession
from app.auth.sessions import revoke
from app.core.db import get_db
from app.core.settings import get_settings
from app.files.models import StoredFile
from app.spaces import audit
from app.spaces.access import live_invite, new_invite, turn_off_invite
from app.spaces.models import Invite, Membership, Space

router = APIRouter(prefix="/api/admin", tags=["admin"], include_in_schema=False)

DB = Annotated[Session, Depends(get_db)]


def _not_found(what: str) -> HTTPException:
    return HTTPException(status.HTTP_404_NOT_FOUND, detail=f"There’s no such {what}.")


# ─── What's shown ───────────────────────────────────────────────────────────


class GroupBrief(BaseModel):
    id: uuid.UUID
    name: str
    role: str


class PersonRow(BaseModel):
    id: uuid.UUID
    name: str
    username: str
    email: str
    created_at: datetime
    # The last time a sign-in of theirs was used (not the admin site's).
    last_active_at: datetime | None
    groups: list[GroupBrief]
    is_site_admin: bool
    suspended: bool


class SessionRow(BaseModel):
    id: uuid.UUID
    client: str
    device_name: str
    app_version: str | None
    created_at: datetime
    last_used_at: datetime
    live: bool


class LogRow(BaseModel):
    id: uuid.UUID
    created_at: datetime
    admin_name: str
    action: str
    target_kind: str
    target_id: uuid.UUID | None
    target_label: str
    details: dict


class PersonDetail(PersonRow):
    bio: str
    photo_id: uuid.UUID | None
    suspended_at: datetime | None
    sessions: list[SessionRow]
    # Bytes of files they uploaded that are still there.
    storage_bytes: int
    days_active_30: int
    log: list[LogRow]


def _groups_of(db: Session, account_ids: list[uuid.UUID]) -> dict[uuid.UUID, list[GroupBrief]]:
    rows = db.execute(
        select(Membership.account_id, Space.id, Space.name, Membership.role)
        .join(Space, Space.id == Membership.space_id)
        .where(Membership.account_id.in_(account_ids), Space.kind == "group")
        .order_by(func.lower(Space.name))
    ).all()
    found: dict[uuid.UUID, list[GroupBrief]] = {a: [] for a in account_ids}
    for account_id, space_id, name, role in rows:
        found[account_id].append(GroupBrief(id=space_id, name=name, role=role))
    return found


def last_active_by_account(db: Session) -> dict[uuid.UUID, datetime]:
    return dict(
        db.execute(  # type: ignore[arg-type]
            select(AuthSession.account_id, func.max(AuthSession.last_used_at))
            .where(AuthSession.client != "admin")
            .group_by(AuthSession.account_id)
        ).all()
    )


def _row(account: Account, last: datetime | None, groups: list[GroupBrief]) -> PersonRow:
    return PersonRow(
        id=account.id,
        name=account.name,
        username=account.username,
        email=account.email,
        created_at=account.created_at,
        last_active_at=last,
        groups=groups,
        is_site_admin=account.is_site_admin,
        suspended=account.suspended_at is not None,
    )


def log_rows(entries: list[AdminLogEntry]) -> list[LogRow]:
    return [
        LogRow(
            id=e.id,
            created_at=e.created_at,
            admin_name=e.admin_name,
            action=e.action,
            target_kind=e.target_kind,
            target_id=e.target_id,
            target_label=e.target_label,
            details=e.details,
        )
        for e in entries
    ]


def _detail(db: Session, account: Account) -> PersonDetail:
    last = last_active_by_account(db).get(account.id)
    now = datetime.now(UTC)
    sessions = db.scalars(
        select(AuthSession)
        .where(AuthSession.account_id == account.id, AuthSession.client != "admin")
        .order_by(AuthSession.last_used_at.desc())
        .limit(20)
    ).all()
    storage = db.scalar(
        select(func.coalesce(func.sum(StoredFile.size), 0)).where(
            StoredFile.uploaded_by == account.id, StoredFile.status == "ready"
        )
    )
    since = date.fromordinal(now.date().toordinal() - 30)
    days = db.scalar(
        select(func.count(func.distinct(AccountActivity.day))).where(
            AccountActivity.account_id == account.id, AccountActivity.day >= since
        )
    )
    entries = db.scalars(
        select(AdminLogEntry)
        .where(AdminLogEntry.target_id == account.id)
        .order_by(AdminLogEntry.created_at.desc())
        .limit(50)
    ).all()
    row = _row(account, last, _groups_of(db, [account.id])[account.id])
    return PersonDetail(
        **row.model_dump(),
        bio=account.bio,
        photo_id=account.photo_id,
        suspended_at=account.suspended_at,
        sessions=[
            SessionRow(
                id=s.id,
                client=s.client,
                device_name=s.device_name,
                app_version=s.app_version,
                created_at=s.created_at,
                last_used_at=s.last_used_at,
                live=s.revoked_at is None and s.expires_at > now,
            )
            for s in sessions
        ],
        storage_bytes=int(storage or 0),
        days_active_30=int(days or 0),
        log=log_rows(list(entries)),
    )


def _person(db: Session, account_id: uuid.UUID) -> Account:
    account = db.get(Account, account_id)
    if account is None:
        raise _not_found("person")
    return account


# ─── People ─────────────────────────────────────────────────────────────────


@router.get("/people")
def admin_people(
    admin: CurrentAdmin,
    db: DB,
    q: Annotated[str, Query(max_length=100)] = "",
) -> list[PersonRow]:
    """Everyone, newest first; `q` searches names, usernames and emails."""
    query = select(Account).order_by(Account.created_at.desc())
    words = q.strip().lstrip("@").lower()
    if words:
        like = f"%{words}%"
        query = query.where(
            or_(
                func.lower(Account.name).like(like),
                Account.username.like(like),
                func.lower(Account.email).like(like),
            )
        )
    accounts = db.scalars(query.limit(1000)).all()
    groups = _groups_of(db, [a.id for a in accounts])
    last = last_active_by_account(db)
    return [_row(a, last.get(a.id), groups[a.id]) for a in accounts]


@router.get("/people/{account_id}")
def admin_person(account_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> PersonDetail:
    return _detail(db, _person(db, account_id))


class NewPerson(BaseModel):
    name: str = Field(max_length=200)
    username: str = Field(max_length=100)
    email: str = Field(max_length=300)


class LinkSent(BaseModel):
    """Whether the email went. When email isn't set up here (a Mac without
    Mailpit, make prod-local), `link` is the link itself, to pass on."""

    emailed: bool
    link: str | None = None


class PersonMade(BaseModel):
    person: PersonDetail
    sent: LinkSent


def _send(account: Account, purpose: str, url: str, admin_name: str) -> LinkSent:
    try:
        emailed = password_links.email_link(account, purpose, url, admin_name)
    except Exception:  # the mail server failed: give the admin the link instead
        emailed = False
    return LinkSent(emailed=emailed, link=None if emailed else url)


@router.post("/people", status_code=status.HTTP_201_CREATED)
def admin_make_person(body: NewPerson, admin: CurrentAdmin, db: DB) -> PersonMade:
    """Make an account. 3den emails them a link to pick their own password."""
    try:
        # A long random password nobody knows, until they pick their own.
        account = make_account(db, body.name, body.username, body.email, secrets.token_urlsafe(32))
    except AccountProblem as problem:
        code = status.HTTP_409_CONFLICT if problem.taken else 422
        raise HTTPException(code, detail=problem.message) from None
    url = password_links.make_link(db, account, "welcome")
    log(db, admin, "person_made", kind="person", target_id=account.id, label=account.name)
    db.commit()
    sent = _send(account, "welcome", url, admin.account.name)
    return PersonMade(person=_detail(db, account), sent=sent)


@router.post("/people/{account_id}/password-link")
def admin_reset_password(account_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> LinkSent:
    """Email them a link to set a new password (works for an hour)."""
    account = _person(db, account_id)
    url = password_links.make_link(db, account, "reset")
    log(db, admin, "password_link_sent", kind="person", target_id=account.id, label=account.name)
    db.commit()
    return _send(account, "reset", url, admin.account.name)


def _sign_out_everywhere(db: Session, account_id: uuid.UUID) -> int:
    sessions = db.scalars(
        select(AuthSession).where(
            AuthSession.account_id == account_id,
            AuthSession.client != "admin",
            AuthSession.revoked_at.is_(None),
        )
    ).all()
    for session in sessions:
        revoke(db, session)
    return len(sessions)


@router.post("/people/{account_id}/sign-out")
def admin_sign_out_person(account_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> PersonDetail:
    """End every sign-in they have (a lost phone)."""
    account = _person(db, account_id)
    ended = _sign_out_everywhere(db, account.id)
    log(
        db,
        admin,
        "signed_out_everywhere",
        kind="person",
        target_id=account.id,
        label=account.name,
        details={"sign_ins": ended},
    )
    db.commit()
    return _detail(db, account)


def _not_yourself(admin: CurrentAdmin, account: Account, doing: str) -> None:
    if account.id == admin.account.id:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=f"You can’t {doing} yourself.")
    if account.is_site_admin:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            detail=f"{account.name} is a site admin. Take that away first, from the "
            "server’s terminal (make_admin --remove).",
        )


@router.post("/people/{account_id}/suspend")
def admin_suspend(account_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> PersonDetail:
    """They can't sign in, and are signed out everywhere. Nothing is deleted."""
    account = _person(db, account_id)
    _not_yourself(admin, account, "suspend")
    if account.suspended_at is None:
        account.suspended_at = datetime.now(UTC)
        _sign_out_everywhere(db, account.id)
        log(db, admin, "person_suspended", kind="person", target_id=account.id, label=account.name)
        db.commit()
    return _detail(db, account)


@router.post("/people/{account_id}/unsuspend")
def admin_unsuspend(account_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> PersonDetail:
    account = _person(db, account_id)
    if account.suspended_at is not None:
        account.suspended_at = None
        log(
            db, admin, "person_unsuspended", kind="person", target_id=account.id, label=account.name
        )
        db.commit()
    return _detail(db, account)


class Deleted(BaseModel):
    # Groups that only they were in, deleted with them.
    groups_deleted: list[str]


@router.delete("/people/{account_id}")
def admin_delete_person(account_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> Deleted:
    """Delete the account right away (Cycle 20's rules: their messages stay,
    from a former member). Refused while they own a group others are in."""
    account = _person(db, account_id)
    _not_yourself(admin, account, "delete")
    label = f"{account.name} (@{account.username})"
    try:
        gone = delete_account(db, account)
    except OwnsGroups as owns:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(owns)) from None
    log(
        db,
        admin,
        "person_deleted",
        kind="person",
        target_id=account_id,
        label=label,
        details={"groups_deleted": gone} if gone else {},
    )
    db.commit()
    return Deleted(groups_deleted=gone)


# ─── Groups ─────────────────────────────────────────────────────────────────


class GroupRow(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime
    members: int
    owner: str | None
    storage_bytes: int
    # The newest message, post, event or file in it (None: nothing yet).
    last_activity_at: datetime | None


class MemberRow(BaseModel):
    id: uuid.UUID
    name: str
    username: str
    role: str
    joined_at: datetime


class InviteOut(BaseModel):
    id: uuid.UUID
    url: str
    created_at: datetime
    expires_at: datetime | None


class GroupDetail(GroupRow):
    description: str
    members_list: list[MemberRow]
    invite: InviteOut | None
    log: list[LogRow]


def last_activity_by_group(db: Session) -> dict[uuid.UUID, datetime]:
    """The newest message, board post, forum thread, event or file in each group."""
    from app.board.models import BoardPost
    from app.chat.models import Conversation, Message
    from app.events.models import Event
    from app.forum.models import ForumThread

    newest: dict[uuid.UUID, datetime] = {}

    def keep(rows: list) -> None:
        for space_id, at in rows:
            if space_id and at and (space_id not in newest or at > newest[space_id]):
                newest[space_id] = at

    keep(
        db.execute(
            select(Conversation.space_id, func.max(Message.created_at))
            .join(Conversation, Conversation.id == Message.conversation_id)
            .group_by(Conversation.space_id)
        ).all()
    )
    for model in (BoardPost, ForumThread, Event, StoredFile):
        keep(
            db.execute(
                select(model.space_id, func.max(model.created_at)).group_by(model.space_id)
            ).all()
        )
    return newest


def storage_by_group(db: Session) -> dict[uuid.UUID, int]:
    return {
        space_id: int(total)
        for space_id, total in db.execute(
            select(StoredFile.space_id, func.sum(StoredFile.size))
            .where(StoredFile.status == "ready")
            .group_by(StoredFile.space_id)
        ).all()
    }


def _group_rows(db: Session, spaces: list[Space]) -> list[GroupRow]:
    ids = [s.id for s in spaces]
    counts = dict(
        db.execute(  # type: ignore[arg-type]
            select(Membership.space_id, func.count())
            .where(Membership.space_id.in_(ids))
            .group_by(Membership.space_id)
        ).all()
    )
    owners = dict(
        db.execute(  # type: ignore[arg-type]
            select(Membership.space_id, Account.name)
            .join(Account, Account.id == Membership.account_id)
            .where(Membership.space_id.in_(ids), Membership.role == "owner")
        ).all()
    )
    storage = storage_by_group(db)
    newest = last_activity_by_group(db)
    return [
        GroupRow(
            id=s.id,
            name=s.name,
            created_at=s.created_at,
            members=counts.get(s.id, 0),
            owner=owners.get(s.id),
            storage_bytes=storage.get(s.id, 0),
            last_activity_at=newest.get(s.id),
        )
        for s in spaces
    ]


def _invite_out(invite: Invite | None) -> InviteOut | None:
    if invite is None:
        return None
    url = f"{get_settings().public_url.rstrip('/')}/#join-{invite.code}"
    return InviteOut(
        id=invite.id, url=url, created_at=invite.created_at, expires_at=invite.expires_at
    )


def _group(db: Session, space_id: uuid.UUID) -> Space:
    space = db.get(Space, space_id)
    if space is None or space.kind != "group":
        raise _not_found("group")
    return space


def _group_detail(db: Session, space: Space) -> GroupDetail:
    row = _group_rows(db, [space])[0]
    members = db.execute(
        select(Account, Membership.role, Membership.joined_at)
        .join(Membership, Membership.account_id == Account.id)
        .where(Membership.space_id == space.id)
        .order_by(func.lower(Account.name))
    ).all()
    entries = db.scalars(
        select(AdminLogEntry)
        .where(AdminLogEntry.target_id == space.id)
        .order_by(AdminLogEntry.created_at.desc())
        .limit(50)
    ).all()
    return GroupDetail(
        **row.model_dump(),
        description=space.description,
        members_list=[
            MemberRow(id=a.id, name=a.name, username=a.username, role=role, joined_at=joined)
            for a, role, joined in members
        ],
        invite=_invite_out(live_invite(db, space.id)),
        log=log_rows(list(entries)),
    )


@router.get("/groups")
def admin_groups(admin: CurrentAdmin, db: DB) -> list[GroupRow]:
    """Every group, by name."""
    spaces = db.scalars(
        select(Space).where(Space.kind == "group").order_by(func.lower(Space.name))
    ).all()
    return _group_rows(db, list(spaces))


@router.get("/groups/{space_id}")
def admin_group(space_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> GroupDetail:
    return _group_detail(db, _group(db, space_id))


@router.post("/groups/{space_id}/invite")
def admin_group_invite(space_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> GroupDetail:
    """The group's invite link: its working one, or a new one if it has none.
    (A group has one link at a time, so this never breaks one already shared.)"""
    space = _group(db, space_id)
    if live_invite(db, space.id) is None:
        new_invite(db, space, None)
        log(db, admin, "invite_made", kind="group", target_id=space.id, label=space.name)
        db.commit()
    return _group_detail(db, space)


@router.delete("/groups/{space_id}/invite")
def admin_group_invite_off(space_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> GroupDetail:
    """Turn the group's invite link off."""
    space = _group(db, space_id)
    if turn_off_invite(db, space.id):
        log(db, admin, "invite_turned_off", kind="group", target_id=space.id, label=space.name)
        db.commit()
    return _group_detail(db, space)


@router.delete("/groups/{space_id}", status_code=status.HTTP_204_NO_CONTENT)
def admin_delete_group(space_id: uuid.UUID, admin: CurrentAdmin, db: DB) -> Response:
    """Delete the group for everyone, with its events and files."""
    space = _group(db, space_id)
    audit.record(db, space, None, "group_deleted")
    log(db, admin, "group_deleted", kind="group", target_id=space.id, label=space.name)
    db.delete(space)
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ─── The admin log ──────────────────────────────────────────────────────────


@router.get("/log")
def admin_log(
    admin: CurrentAdmin,
    db: DB,
    before: datetime | None = None,
    kind: Literal["", "person", "group"] = "",
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[LogRow]:
    """The admin log, newest first. `before`: the oldest one shown so far."""
    query = select(AdminLogEntry).order_by(AdminLogEntry.created_at.desc()).limit(limit)
    if before is not None:
        query = query.where(AdminLogEntry.created_at < before)
    if kind:
        query = query.where(AdminLogEntry.target_kind == kind)
    return log_rows(list(db.scalars(query)))
