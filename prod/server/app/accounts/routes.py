"""You: /api/v1/me, your profile, and your signed-in devices; finding
someone by username. Profile photos are in photos.py."""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts import photos, rules
from app.accounts.models import Account
from app.accounts.rules import normalize_username
from app.accounts.schemas import AccountOut, ProfileChanges, SessionOut
from app.auth.models import AuthSession
from app.auth.sessions import CurrentAuth, clear_session_cookie, live_sessions, revoke
from app.core import ratelimit
from app.core.db import get_db
from app.spaces.schemas import Person, errors

router = APIRouter(prefix="/api/v1/me", tags=["me"])
people = APIRouter(prefix="/api/v1/accounts", tags=["me"])

DB = Annotated[Session, Depends(get_db)]


@router.get("")
def read_me(auth: CurrentAuth) -> AccountOut:
    """The signed-in account."""
    return AccountOut.model_validate(auth.account)


@router.patch("", responses=errors(400, 401, 409))
def update_me(body: ProfileChanges, auth: CurrentAuth, db: DB) -> AccountOut:
    """Change your profile (Cycle 19): only what's sent changes. Everyone
    sees the new name, username and photo wherever you show up."""
    account = auth.account
    sent = body.model_fields_set

    def bad(problem: str | None) -> None:
        if problem:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail=problem)

    if body.name is not None:
        name = " ".join(body.name.split())
        bad(rules.name_problem(name))
        account.name = name
    if body.username is not None:
        username = normalize_username(body.username)
        bad(rules.username_problem(username))
        if username != account.username:
            owner = db.scalar(select(Account.id).where(Account.username == username))
            if owner is not None:
                raise HTTPException(status.HTTP_409_CONFLICT, detail=f"@{username} is taken.")
            account.username = username
    if body.bio is not None:
        bio = body.bio.strip()
        bad(rules.bio_problem(bio))
        account.bio = bio
    if "color" in sent:
        account.color = body.color.upper() if body.color else None
    if "photo_id" in sent and body.photo_id != account.photo_id:
        if body.photo_id is not None and not photos.ready_photo(db, body.photo_id, account.id):
            bad("That photo hasn’t finished uploading. Try it again.")
        old = account.photo_id
        account.photo_id = body.photo_id
        photos.drop_photo(db, old)
    db.commit()
    db.refresh(account)
    return AccountOut.model_validate(account)


@router.get("/sessions")
def read_sessions(auth: CurrentAuth, db: DB) -> list[SessionOut]:
    """Your signed-in devices, most recently used first. `current` is this one."""
    return [
        SessionOut.model_validate(s).model_copy(update={"current": s.id == auth.session.id})
        for s in live_sessions(db, auth.account.id)
    ]


@router.delete("/sessions/{session_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_session(session_id: uuid.UUID, auth: CurrentAuth, db: DB) -> Response:
    """Sign out one of your devices (this one too, if you pick it)."""
    session = db.get(AuthSession, session_id)
    if session is None or session.account_id != auth.account.id or session.revoked_at:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="No such session.")
    revoke(db, session)
    db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    if session.id == auth.session.id:
        clear_session_cookie(response)
    return response


@people.get("/{username}", responses=errors(401, 404, 429))
def find_account(username: str, auth: CurrentAuth, db: DB) -> Person:
    """Someone, by username (with or without the @): to invite them to an event."""
    ratelimit.lookups_by_account.hit(str(auth.account.id))
    account = db.scalar(select(Account).where(Account.username == normalize_username(username)))
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="There’s no one with that username.")
    return Person.model_validate(account)
