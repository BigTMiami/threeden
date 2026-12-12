"""Signing in to the admin site, and who's asking (docs/dev_plan_admin.md,
"Who can get in").

- Only accounts marked site admin (app/tools/make_admin.py) can sign in.
  Anyone else gets the same "doesn't match" as a wrong password.
- The sign-in is a session with client "admin", lasting ADMIN_SESSION_HOURS,
  in its own cookie (Settings.admin_cookie_name). The 3den site and apps
  never accept it (app/auth/sessions.py), and the admin site accepts
  nothing else.
- `log` writes the admin log: every change an admin makes.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.accounts import rules
from app.accounts.models import Account
from app.admin.models import AdminLogEntry
from app.auth import passwords
from app.auth.models import AuthSession
from app.auth.routes import WRONG_LOGIN, client_ip
from app.auth.sessions import create_session, find_session, revoke
from app.core import ratelimit
from app.core.db import get_db
from app.core.settings import get_settings

router = APIRouter(prefix="/api/admin", tags=["admin"], include_in_schema=False)

DB = Annotated[Session, Depends(get_db)]


@dataclass
class Admin:
    account: Account
    session: AuthSession


def _cookie(request: Request) -> str | None:
    return request.cookies.get(get_settings().admin_cookie_name)


def current_admin(request: Request, db: DB) -> Admin:
    """The signed-in admin; 401 otherwise."""
    token = _cookie(request)
    session = find_session(db, token) if token else None
    if (
        session is None
        or session.client != "admin"
        or not session.account.is_site_admin
        or session.account.suspended_at is not None
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="Please sign in.")
    return Admin(account=session.account, session=session)


CurrentAdmin = Annotated[Admin, Depends(current_admin)]


def log(
    db: Session,
    admin: Admin,
    action: str,
    *,
    kind: str = "",
    target_id: uuid.UUID | None = None,
    label: str = "",
    details: dict[str, Any] | None = None,
) -> None:
    """Add to the admin log (not committed)."""
    db.add(
        AdminLogEntry(
            admin_id=admin.account.id,
            admin_name=admin.account.name,
            action=action,
            target_kind=kind,
            target_id=target_id,
            target_label=label[:200],
            details=details or {},
        )
    )


# ─── Signing in ─────────────────────────────────────────────────────────────


class AdminSignIn(BaseModel):
    login: str = Field(max_length=500)
    password: str = Field(max_length=1000)


class AdminSite(BaseModel):
    name: str
    url: str


class AdminMe(BaseModel):
    id: uuid.UUID
    name: str
    username: str
    email: str
    # This server's environment ("testing", "production", "development"),
    # and the switch's other admin sites.
    environment: str
    sites: list[AdminSite]
    expires_at: datetime


def _sites() -> list[AdminSite]:
    sites = []
    for part in get_settings().admin_sites.split(","):
        name, _, url = part.partition("=")
        if name.strip() and url.strip():
            sites.append(AdminSite(name=name.strip(), url=url.strip().rstrip("/")))
    return sites


def me_out(admin: Admin) -> AdminMe:
    account = admin.account
    return AdminMe(
        id=account.id,
        name=account.name,
        username=account.username,
        email=account.email,
        environment=get_settings().app_env,
        sites=_sites(),
        expires_at=admin.session.expires_at,
    )


def _set_cookie(response: Response, token: str) -> None:
    settings = get_settings()
    response.set_cookie(
        settings.admin_cookie_name,
        token,
        max_age=settings.admin_session_hours * 60 * 60,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        # Strict: the admin site is never opened from a link on another site
        # with its sign-in in tow.
        samesite="strict",
    )


@router.post("/signin")
def admin_sign_in(body: AdminSignIn, request: Request, response: Response, db: DB) -> AdminMe:
    """Sign in to the admin site (site admins only)."""
    login = rules.normalize_username(body.login)
    ratelimit.signin_by_ip.hit(client_ip(request))
    ratelimit.signin_by_login.hit(login)
    account = db.scalar(
        select(Account).where(or_(Account.username == login, func.lower(Account.email) == login))
    )
    good = passwords.check_password(body.password, account.password_hash if account else None)
    if not good or account is None or not account.is_site_admin or account.suspended_at:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=WRONG_LOGIN)
    hours = get_settings().admin_session_hours
    token = create_session(db, account, "admin", "Admin site", lasts=timedelta(hours=hours))
    db.flush()
    session = find_session(db, token)
    assert session is not None
    admin = Admin(account=account, session=session)
    log(db, admin, "signed_in", kind="person", target_id=account.id, label=account.name)
    db.commit()
    _set_cookie(response, token)
    return me_out(admin)


@router.post("/signout", status_code=status.HTTP_204_NO_CONTENT)
def admin_sign_out(request: Request, db: DB) -> Response:
    token = _cookie(request)
    session = find_session(db, token) if token else None
    if session is not None and session.client == "admin":
        revoke(db, session)
        db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    settings = get_settings()
    response.delete_cookie(
        settings.admin_cookie_name,
        path="/",
        httponly=True,
        secure=settings.cookie_secure,
        samesite="strict",
    )
    return response


@router.get("/me")
def admin_me(admin: CurrentAdmin) -> AdminMe:
    return me_out(admin)


def now() -> datetime:
    return datetime.now(UTC)
