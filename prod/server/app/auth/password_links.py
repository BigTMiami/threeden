"""Links to set your password (docs/dev_plan_admin.md, "People").

An admin makes an account (a "welcome" link) or resets someone's password
(a "reset" link). 3den emails the link; the person opens it, picks a
password, and is signed out everywhere else. The admin never knows it.

The link is `<site>/set-password.html#<token>`: the token is after the #, so
it never reaches a server's log. A link works once, for 3 days (welcome) or
1 hour (reset), and a new link replaces any older one.

    GET  /api/v1/auth/password-link/{token}   whose link is this (to greet them)
    POST /api/v1/auth/password-link/{token}   set the password
"""

import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.accounts import rules
from app.accounts.models import Account
from app.auth import passwords
from app.auth.models import AuthSession, PasswordLink
from app.auth.routes import client_ip
from app.auth.sessions import hash_token
from app.core import ratelimit
from app.core.db import get_db
from app.core.settings import get_settings
from app.notifications import mail
from app.notifications.models import Device
from app.spaces.schemas import errors

router = APIRouter(prefix="/api/v1/auth/password-link", tags=["auth"])

DB = Annotated[Session, Depends(get_db)]

LASTS = {"welcome": timedelta(days=3), "reset": timedelta(hours=1)}
BAD_LINK = "This link doesn’t work any more. Ask for a new one."


def make_link(db: Session, account: Account, purpose: str) -> str:
    """A new link (not committed); older ones stop working. Returns its URL."""
    token = secrets.token_urlsafe(32)
    db.execute(delete(PasswordLink).where(PasswordLink.account_id == account.id))
    db.add(
        PasswordLink(
            account_id=account.id,
            token_hash=hash_token(token),
            purpose=purpose,
            expires_at=datetime.now(UTC) + LASTS[purpose],
        )
    )
    db.flush()
    return f"{get_settings().public_url.rstrip('/')}/set-password.html#{token}"


def email_link(account: Account, purpose: str, url: str, admin_name: str) -> bool:
    """Email the link. False when email isn't set up here."""
    if purpose == "welcome":
        subject = "Your 3den account is ready"
        lines = [
            f"Hi {account.name}, {admin_name} made you an account on 3den.",
            f"Your username is @{account.username}. Pick a password to start. "
            "This link works for 3 days.",
        ]
        button = (url, "Pick a password")
    else:
        subject = "Set a new 3den password"
        lines = [
            f"Hi {account.name}, {admin_name} sent you a link to set a new password "
            f"for @{account.username}.",
            "It works for an hour. If you didn’t ask for it, you can ignore this email; "
            "your password stays as it is.",
        ]
        button = (url, "Set a new password")
    return mail.deliver(mail.compose(account.name, account.email, subject, lines, button))


def _link(db: Session, token: str) -> PasswordLink | None:
    link = db.scalar(select(PasswordLink).where(PasswordLink.token_hash == hash_token(token)))
    if link is None or link.used_at is not None or link.expires_at <= datetime.now(UTC):
        return None
    return link


class PasswordLinkOut(BaseModel):
    name: str
    username: str
    purpose: str


class NewPassword(BaseModel):
    password: str = Field(max_length=1000)


@router.get("/{token}", responses=errors(404))
def read_password_link(token: str, request: Request, db: DB) -> PasswordLinkOut:
    """Whose link this is, if it still works."""
    ratelimit.signin_by_ip.hit(client_ip(request))
    link = _link(db, token)
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=BAD_LINK)
    account = db.get(Account, link.account_id)
    assert account is not None
    return PasswordLinkOut(name=account.name, username=account.username, purpose=link.purpose)


@router.post("/{token}", status_code=status.HTTP_204_NO_CONTENT, responses=errors(404, 422))
def use_password_link(token: str, body: NewPassword, request: Request, db: DB) -> None:
    """Set the password. Every device is signed out; sign in with the new one."""
    ratelimit.signin_by_ip.hit(client_ip(request))
    link = _link(db, token)
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail=BAD_LINK)
    problem = rules.password_problem(body.password)
    if problem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, detail=problem)
    account = db.get(Account, link.account_id)
    assert account is not None
    account.password_hash = passwords.hash_password(body.password)
    now = datetime.now(UTC)
    link.used_at = now
    sessions = select(AuthSession.id).where(
        AuthSession.account_id == account.id, AuthSession.revoked_at.is_(None)
    )
    db.execute(delete(Device).where(Device.session_id.in_(sessions)))
    db.execute(
        update(AuthSession)
        .where(AuthSession.account_id == account.id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=now)
    )
    db.commit()


def tidy(db: Session) -> None:
    """The worker, hourly: links used or expired over a day ago go."""
    old = datetime.now(UTC) - timedelta(days=1)
    db.execute(
        delete(PasswordLink).where((PasswordLink.expires_at < old) | (PasswordLink.used_at < old))
    )
    db.commit()
