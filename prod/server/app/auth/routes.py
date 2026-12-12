"""Sign up, sign in, sign out: /api/v1/auth/…"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.accounts import rules
from app.accounts.making import AccountProblem, make_account
from app.accounts.models import Account
from app.accounts.schemas import AccountOut, SignedIn, SignInIn, SignUpIn
from app.auth import passwords
from app.auth.sessions import (
    clean_device_name,
    clear_session_cookie,
    create_session,
    device_name_from_user_agent,
    find_session,
    revoke,
    set_session_cookie,
    token_from,
)
from app.core import ratelimit
from app.core.db import get_db
from app.core.settings import get_settings
from app.spaces.access import BAD_LINK, add_member, invite_by_code
from app.spaces.models import Space
from app.spaces.schemas import SpaceBrief, errors

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

DB = Annotated[Session, Depends(get_db)]

WRONG_LOGIN = "That username or email and password don’t match."
INVITE_ONLY = "3den is invite-only for now. Ask someone in a group for an invite link."
SUSPENDED = "This account is turned off for now. Ask the people who run 3den about it."


def client_ip(request: Request) -> str:
    # Uvicorn takes this from Caddy's X-Forwarded-For (FORWARDED_ALLOW_IPS in compose.yaml).
    return request.client.host if request.client else "unknown"


def _start(
    db: Session,
    request: Request,
    response: Response,
    account: Account,
    client: str,
    device_name: str | None,
) -> SignedIn:
    if client == "web":
        name = clean_device_name(device_name) or device_name_from_user_agent(
            request.headers.get("user-agent", "")
        )
    else:
        name = clean_device_name(device_name) or f"3den app ({client})"
    token = create_session(
        db, account, client, name, app_version=request.headers.get("x-client-version")
    )
    db.commit()
    out = AccountOut.model_validate(account)
    if client == "web":
        set_session_cookie(response, token)
        return SignedIn(account=out)
    return SignedIn(account=out, token=token)


def _unprocessable(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, detail=detail)


@router.post("/signup", status_code=status.HTTP_201_CREATED, responses=errors(403, 409, 429))
def sign_up(body: SignUpIn, request: Request, response: Response, db: DB) -> SignedIn:
    """Make an account and sign in as it.

    With `invite_code`, the account joins that group too, in one go. When
    sign-up is invite-only (`SIGNUP_MODE=invite`; `signup` in /api/health),
    the code is required: without it, or with a link that no longer works,
    the answer is 403 and no account is made."""
    ratelimit.signup_by_ip.hit(client_ip(request))

    invite = None
    if body.invite_code:
        invite = invite_by_code(db, body.invite_code)
        if invite is None:
            raise HTTPException(status.HTTP_403_FORBIDDEN, detail=BAD_LINK)
    elif get_settings().signup_mode == "invite":
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=INVITE_ONLY)

    try:
        account = make_account(db, body.name, body.username, body.email, body.password)
    except AccountProblem as problem:
        if problem.taken:
            raise HTTPException(status.HTTP_409_CONFLICT, detail=problem.message) from None
        raise _unprocessable(problem.message) from None

    joined = None
    if invite is not None:
        space = db.get(Space, invite.space_id)
        assert space is not None
        add_member(db, space, account.id)
        joined = SpaceBrief.model_validate(space)
    signed_in = _start(db, request, response, account, body.client, body.device_name)
    return signed_in.model_copy(update={"joined": joined})


@router.post("/signin", responses=errors(401, 403, 429))
def sign_in(body: SignInIn, request: Request, response: Response, db: DB) -> SignedIn:
    """Sign in with a username (or @username) or email, and a password."""
    login = rules.normalize_username(body.login)
    ratelimit.signin_by_ip.hit(client_ip(request))
    ratelimit.signin_by_login.hit(login)

    account = db.scalar(
        select(Account).where(or_(Account.username == login, func.lower(Account.email) == login))
    )
    # Checked even when there's no account, so both take the same time.
    if not passwords.check_password(body.password, account.password_hash if account else None):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail=WRONG_LOGIN)
    assert account is not None
    if account.suspended_at is not None:
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail=SUSPENDED)

    if passwords.needs_rehash(account.password_hash):
        account.password_hash = passwords.hash_password(body.password)
    return _start(db, request, response, account, body.client, body.device_name)


@router.post("/signout", status_code=status.HTTP_204_NO_CONTENT)
def sign_out(request: Request, db: DB) -> Response:
    """End this device's session. Other devices stay signed in. Fine to call twice."""
    token = token_from(request)
    session = find_session(db, token) if token else None
    if session is not None:
        revoke(db, session)
        db.commit()
    response = Response(status_code=status.HTTP_204_NO_CONTENT)
    clear_session_cookie(response)
    return response
