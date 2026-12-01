"""Sign-up with an invite link, and invite-only sign-up (Cycle 8, Phase C).

Leo owns Porch Lights, which has a live invite link. In "invite" mode
(SIGNUP_MODE, the testing server) an account needs that link; in "open"
mode (the default: Macs and CI) the link is optional, and joins the group.
"""

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.routes import INVITE_ONLY
from app.core.settings import get_settings
from app.spaces.access import BAD_LINK, new_invite, role_in, turn_off_invite
from app.spaces.models import Invite, Membership, Space
from app.tools.make_account import run as make_account_here

NEW = {
    "name": "Rosa Parks",
    "username": "rosa.parks",
    "email": "rosa@example.com",
    "password": "correct horse battery",
    "client": "ios",
}


@dataclass
class Porch:
    db: Session
    space: Space
    code: str

    def invite(self) -> Invite:
        found = self.db.scalar(select(Invite).where(Invite.code == self.code))
        assert found is not None
        return found


@pytest.fixture
def porch(db: Session) -> Porch:
    leo = Account(username="leo", email="leo@example.com", name="Leo", password_hash="x")
    db.add(leo)
    db.flush()
    space = Space(slug="porch", name="Porch Lights", visibility="private", joining="invite")
    db.add(space)
    db.flush()
    db.add(Membership(space_id=space.id, account_id=leo.id, role="owner"))
    code = new_invite(db, space, leo.id).code
    db.commit()
    return Porch(db, space, code)


@pytest.fixture
def invite_only() -> Iterator[None]:
    settings = get_settings()
    settings.signup_mode = "invite"
    yield
    settings.signup_mode = "open"


def sign_up(client: TestClient, **changes):
    return client.post("/api/v1/auth/signup", json={**NEW, **changes})


def accounts(db: Session) -> list[str]:
    return sorted(db.scalars(select(Account.username)).all())


# ─── Invite-only ────────────────────────────────────────────────────────────


@pytest.mark.usefixtures("invite_only")
def test_health_says_invite_only(client: TestClient) -> None:
    assert client.get("/api/health").json()["signup"] == "invite"


@pytest.mark.usefixtures("invite_only")
def test_no_code_is_refused(client: TestClient, porch: Porch) -> None:
    response = sign_up(client)
    assert response.status_code == 403
    assert response.json()["detail"] == INVITE_ONLY
    assert accounts(porch.db) == ["leo"]


@pytest.mark.usefixtures("invite_only")
def test_a_wrong_code_is_refused(client: TestClient, porch: Porch) -> None:
    response = sign_up(client, invite_code="nosuchcode234")
    assert (response.status_code, response.json()["detail"]) == (403, BAD_LINK)
    assert accounts(porch.db) == ["leo"]


@pytest.mark.usefixtures("invite_only")
def test_an_expired_link_is_refused(client: TestClient, porch: Porch) -> None:
    porch.invite().expires_at = datetime.now(UTC) - timedelta(minutes=1)
    porch.db.commit()
    assert sign_up(client, invite_code=porch.code).status_code == 403
    assert accounts(porch.db) == ["leo"]


@pytest.mark.usefixtures("invite_only")
def test_a_turned_off_link_is_refused(client: TestClient, porch: Porch) -> None:
    turn_off_invite(porch.db, porch.space.id)
    porch.db.commit()
    assert sign_up(client, invite_code=porch.code).status_code == 403
    assert accounts(porch.db) == ["leo"]


@pytest.mark.usefixtures("invite_only")
def test_a_good_code_makes_the_account_and_joins(client: TestClient, porch: Porch) -> None:
    response = sign_up(client, invite_code=porch.code.upper())  # any capitals
    assert response.status_code == 201, response.text
    body = response.json()
    assert body["token"]
    assert body["joined"]["id"] == str(porch.space.id)
    assert body["joined"]["name"] == "Porch Lights"
    rosa = porch.db.scalar(select(Account).where(Account.username == "rosa.parks"))
    assert rosa is not None
    assert role_in(porch.db, porch.space.id, rosa.id) == "member"
    # Signed in, and in the group.
    mine = client.get("/api/v1/me/spaces", headers={"Authorization": f"Bearer {body['token']}"})
    assert [s["name"] for s in mine.json()] == ["Porch Lights"]


@pytest.mark.usefixtures("invite_only")
def test_bad_fields_with_a_good_code_join_nothing(client: TestClient, porch: Porch) -> None:
    response = sign_up(client, invite_code=porch.code, password="short")
    assert response.status_code == 422
    assert accounts(porch.db) == ["leo"]
    assert sign_up(client, invite_code=porch.code, username="leo").status_code == 409


@pytest.mark.usefixtures("invite_only")
def test_signing_in_is_unchanged(client: TestClient, porch: Porch) -> None:
    sign_up(client, invite_code=porch.code)
    response = client.post(
        "/api/v1/auth/signin",
        json={"login": "rosa.parks", "password": NEW["password"], "client": "ios"},
    )
    assert response.status_code == 200


# ─── Open (the default) ─────────────────────────────────────────────────────


def test_open_needs_no_code(client: TestClient, porch: Porch) -> None:
    assert client.get("/api/health").json()["signup"] == "open"
    response = sign_up(client)
    assert response.status_code == 201
    assert response.json()["joined"] is None
    assert accounts(porch.db) == ["leo", "rosa.parks"]


def test_open_with_a_code_joins_too(client: TestClient, porch: Porch) -> None:
    response = sign_up(client, invite_code=porch.code)
    assert response.status_code == 201
    assert response.json()["joined"]["name"] == "Porch Lights"


def test_open_with_a_dead_code_says_so(client: TestClient, porch: Porch) -> None:
    """The person meant to join: don't make an account that silently isn't in the group."""
    turn_off_invite(porch.db, porch.space.id)
    porch.db.commit()
    response = sign_up(client, invite_code=porch.code)
    assert (response.status_code, response.json()["detail"]) == (403, BAD_LINK)
    assert accounts(porch.db) == ["leo"]


# ─── The server command ─────────────────────────────────────────────────────


def answers(*given: str):
    queue = list(given)
    return lambda _prompt: queue.pop(0)


@pytest.mark.usefixtures("invite_only")
def test_make_account_from_the_terminal(porch: Porch) -> None:
    said: list[str] = []
    made = make_account_here(
        porch.db,
        ask=answers("Tony M", "tony", "tony@example.com"),
        ask_secret=answers("correct horse battery", "correct horse battery"),
        say=said.append,
    )
    assert made
    assert said[-1] == "Made @tony. Sign in on the site or in the app."
    assert accounts(porch.db) == ["leo", "tony"]


def test_make_account_checks_like_sign_up(porch: Porch) -> None:
    said: list[str] = []
    ask = answers("Leo Again", "leo", "other@example.com")
    secret = answers("correct horse battery", "correct horse battery")
    assert not make_account_here(porch.db, ask=ask, ask_secret=secret, say=said.append)
    assert said[-1] == "@leo is taken. Nothing was made."
    mismatch = answers("correct horse battery", "something else entirely")
    ask = answers("Tony M", "tony", "tony@example.com")
    assert not make_account_here(porch.db, ask=ask, ask_secret=mismatch, say=said.append)
    assert said[-1] == "The two passwords don’t match. Nothing was made."
    assert accounts(porch.db) == ["leo"]
