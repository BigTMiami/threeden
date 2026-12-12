"""The admin site's server side (docs/dev_plan_admin.md).

The same world as test_events.py: Leo owns 14 Juniper Lane, where Maya is
an admin; Grace owns Eastside Mutual Aid, where Leo is a member. Olive is
in neither. Leo is a site admin here.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from email.message import EmailMessage

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.admin import alerts, infra, watch
from app.admin.models import AccountActivity, AdminLogEntry, ServerError
from app.auth import passwords
from app.auth.models import AuthSession
from app.auth.sessions import hash_token
from app.chat.models import Conversation, Message
from app.core.settings import get_settings
from app.notifications import mail
from app.spaces.models import Membership, Space
from app.tools import make_admin
from tests.event_world import World

ADMIN = "/api/admin"
API = "/api/v1"
PASSWORD = "correct horse battery"


@pytest.fixture
def admin_world(world: World, db: Session) -> World:
    for name in ("leo", "olive"):
        world.people[name].password_hash = passwords.hash_password(PASSWORD)
    world.people["leo"].is_site_admin = True
    db.commit()
    return world


@pytest.fixture
def emails(monkeypatch: pytest.MonkeyPatch) -> Iterator[list[EmailMessage]]:
    """Emails "sent" (none really go), with email set up."""
    sent: list[EmailMessage] = []

    def deliver(message: EmailMessage) -> bool:
        sent.append(message)
        return True

    monkeypatch.setattr(mail, "deliver", deliver)
    monkeypatch.setattr(get_settings(), "smtp_host", "mail.example")
    yield sent


def _sign_in(browser: TestClient, login: str = "leo", password: str = PASSWORD):
    return browser.post(f"{ADMIN}/signin", json={"login": login, "password": password})


@pytest.fixture
def admin(browser: TestClient, admin_world: World) -> TestClient:
    signed = _sign_in(browser)
    assert signed.status_code == 200, signed.text
    return browser


# ─── Signing in ─────────────────────────────────────────────────────────────


def test_only_site_admins_sign_in(browser: TestClient, admin_world: World) -> None:
    refused = _sign_in(browser, "olive")
    assert refused.status_code == 401
    assert refused.json()["detail"] == "That username or email and password don’t match."
    assert _sign_in(browser, "leo", "wrong password").status_code == 401

    signed = _sign_in(browser)
    assert signed.status_code == 200
    assert signed.json()["username"] == "leo"
    me = browser.get(f"{ADMIN}/me")
    assert me.status_code == 200
    # Lasts 8 hours, not 90 days.
    expires = datetime.fromisoformat(me.json()["expires_at"])
    assert expires - datetime.now(UTC) < timedelta(hours=8, minutes=1)


def test_admin_and_site_sign_ins_stay_apart(
    browser: TestClient, client: TestClient, admin_world: World, db: Session
) -> None:
    before = len(db.scalars(select(AccountActivity)).all())
    _sign_in(browser)
    # The admin sign-in doesn't work on the 3den site…
    assert browser.get(f"{API}/me").status_code == 401
    token = db.scalar(select(AuthSession).where(AuthSession.client == "admin"))
    assert token is not None
    # …and a 3den sign-in doesn't work on the admin site.
    assert client.get(f"{ADMIN}/me", headers=admin_world.auth("leo")).status_code == 401
    # An admin sign-in isn't activity.
    assert len(db.scalars(select(AccountActivity)).all()) == before


def test_signing_out(admin: TestClient) -> None:
    assert admin.post(f"{ADMIN}/signout").status_code == 204
    assert admin.get(f"{ADMIN}/me").status_code == 401


def test_no_longer_an_admin(admin: TestClient, admin_world: World, db: Session) -> None:
    admin_world.people["leo"].is_site_admin = False
    db.commit()
    assert admin.get(f"{ADMIN}/people").status_code == 401


# ─── People ─────────────────────────────────────────────────────────────────


def test_people_list_and_search(admin: TestClient, admin_world: World) -> None:
    everyone = admin.get(f"{ADMIN}/people").json()
    assert {p["username"] for p in everyone} == {"leo", "maya", "grace", "olive"}
    leo = next(p for p in everyone if p["username"] == "leo")
    assert leo["is_site_admin"] is True
    assert {g["name"] for g in leo["groups"]} == {"14 Juniper Lane", "Eastside Mutual Aid"}

    found = admin.get(f"{ADMIN}/people", params={"q": "@GRA"}).json()
    assert [p["username"] for p in found] == ["grace"]

    detail = admin.get(f"{ADMIN}/people/{leo['id']}").json()
    assert detail["email"] == "leo@example.com"
    assert detail["sessions"]  # the world's sign-in


def test_making_an_account_emails_a_password_link(
    admin: TestClient, other_browser: TestClient, emails: list[EmailMessage], db: Session
) -> None:
    made = admin.post(
        f"{ADMIN}/people", json={"name": "Nia Newcomer", "username": "nia", "email": "nia@x.org"}
    )
    assert made.status_code == 201, made.text
    assert made.json()["sent"] == {"emailed": True, "link": None}
    assert len(emails) == 1
    assert emails[0]["To"] == "Nia Newcomer <nia@x.org>"
    body = emails[0].get_body(("plain",))
    assert body is not None
    text = body.get_content()
    url = next(w for w in text.split() if "set-password.html#" in w)
    token = url.split("#", 1)[1]

    # Taken usernames are refused.
    again = admin.post(
        f"{ADMIN}/people", json={"name": "Nia Two", "username": "nia", "email": "n2@x.org"}
    )
    assert again.status_code == 409

    # Nia opens the link and picks a password.
    link = other_browser.get(f"{API}/auth/password-link/{token}")
    assert link.json() == {"name": "Nia Newcomer", "username": "nia", "purpose": "welcome"}
    short = other_browser.post(f"{API}/auth/password-link/{token}", json={"password": "x"})
    assert short.status_code == 422
    done = other_browser.post(
        f"{API}/auth/password-link/{token}", json={"password": "nia's own password"}
    )
    assert done.status_code == 204
    signed = other_browser.post(
        f"{API}/auth/signin", json={"login": "nia", "password": "nia's own password"}
    )
    assert signed.status_code == 200
    # The link works once.
    assert other_browser.get(f"{API}/auth/password-link/{token}").status_code == 404

    entry = db.scalar(select(AdminLogEntry).where(AdminLogEntry.action == "person_made"))
    assert entry is not None and entry.target_label == "Nia Newcomer"


def test_password_link_without_email(
    admin: TestClient, admin_world: World, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Where email isn't set up, the admin gets the link to pass on."""
    monkeypatch.setattr(get_settings(), "smtp_host", "")
    olive = admin_world.people["olive"].id
    sent = admin.post(f"{ADMIN}/people/{olive}/password-link").json()
    assert sent["emailed"] is False
    assert "/set-password.html#" in sent["link"]


def test_reset_signs_out_everywhere(
    admin: TestClient,
    client: TestClient,
    admin_world: World,
    emails: list[EmailMessage],
) -> None:
    olive = admin_world.people["olive"].id
    assert admin.post(f"{ADMIN}/people/{olive}/password-link").json()["emailed"] is True
    body = emails[0].get_body(("plain",))
    assert body is not None
    token = body.get_content().split("set-password.html#", 1)[1].split()[0]
    assert client.get(f"{API}/me", headers=admin_world.auth("olive")).status_code == 200
    client.post(f"{API}/auth/password-link/{token}", json={"password": "olive new password"})
    assert client.get(f"{API}/me", headers=admin_world.auth("olive")).status_code == 401


def test_suspending(admin: TestClient, client: TestClient, admin_world: World) -> None:
    olive = admin_world.people["olive"]
    assert client.get(f"{API}/me", headers=admin_world.auth("olive")).status_code == 200

    suspended = admin.post(f"{ADMIN}/people/{olive.id}/suspend")
    assert suspended.json()["suspended"] is True
    # Signed out everywhere, and can't sign in.
    assert client.get(f"{API}/me", headers=admin_world.auth("olive")).status_code == 401
    refused = client.post(
        f"{API}/auth/signin", json={"login": "olive", "password": PASSWORD, "client": "ios"}
    )
    assert refused.status_code == 403
    assert "turned off" in refused.json()["detail"]

    assert admin.post(f"{ADMIN}/people/{olive.id}/unsuspend").json()["suspended"] is False
    back = client.post(
        f"{API}/auth/signin", json={"login": "olive", "password": PASSWORD, "client": "ios"}
    )
    assert back.status_code == 200

    # Not yourself, and not another admin.
    leo = admin_world.people["leo"].id
    assert admin.post(f"{ADMIN}/people/{leo}/suspend").status_code == 409


def test_sign_out_everywhere(admin: TestClient, client: TestClient, admin_world: World) -> None:
    maya = admin_world.people["maya"].id
    out = admin.post(f"{ADMIN}/people/{maya}/sign-out")
    assert out.status_code == 200
    assert client.get(f"{API}/me", headers=admin_world.auth("maya")).status_code == 401
    # The admin's own admin sign-in is untouched.
    assert admin.get(f"{ADMIN}/me").status_code == 200


def test_deleting_an_account(admin: TestClient, admin_world: World, db: Session) -> None:
    w = admin_world
    chat = Conversation(kind="group", space_id=w.juniper.id, module_id="chat")
    db.add(chat)
    db.flush()
    db.add(Message(conversation_id=chat.id, author_id=w.people["maya"].id, body="See you!"))
    db.commit()

    # Grace owns a group Leo is in: hand it over first.
    grace = admin.delete(f"{ADMIN}/people/{w.people['grace'].id}")
    assert grace.status_code == 409
    assert "Eastside Mutual Aid" in grace.json()["detail"]
    # Not another site admin.
    assert admin.delete(f"{ADMIN}/people/{w.people['leo'].id}").status_code == 409

    maya_id = w.people["maya"].id
    gone = admin.delete(f"{ADMIN}/people/{maya_id}")
    assert gone.status_code == 200
    assert gone.json() == {"groups_deleted": []}
    db.expire_all()
    assert db.get(Account, maya_id) is None
    # Her message stays, from a former member.
    message = db.scalar(select(Message))
    assert message is not None and message.author_id is None
    entry = db.scalar(select(AdminLogEntry).where(AdminLogEntry.action == "person_deleted"))
    assert entry is not None and entry.target_label == "Maya (@maya)"


def test_deleting_takes_groups_only_they_are_in(
    admin: TestClient, admin_world: World, db: Session
) -> None:
    olive = admin_world.people["olive"]
    solo = Space(name="Olive's corner")
    db.add(solo)
    db.flush()
    db.add(Membership(space_id=solo.id, account_id=olive.id, role="owner"))
    db.commit()
    gone = admin.delete(f"{ADMIN}/people/{olive.id}")
    assert gone.json() == {"groups_deleted": ["Olive's corner"]}
    db.expire_all()
    assert db.get(Space, solo.id) is None


# ─── Groups ─────────────────────────────────────────────────────────────────


def test_groups(admin: TestClient, admin_world: World, db: Session) -> None:
    groups = admin.get(f"{ADMIN}/groups").json()
    assert [g["name"] for g in groups] == ["14 Juniper Lane", "Eastside Mutual Aid"]
    juniper = next(g for g in groups if g["name"] == "14 Juniper Lane")
    assert juniper["owner"] == "Leo" and juniper["members"] == 2

    space_id = admin_world.juniper.id
    detail = admin.get(f"{ADMIN}/groups/{space_id}").json()
    assert {m["username"] for m in detail["members_list"]} == {"leo", "maya"}
    assert detail["invite"] is None

    made = admin.post(f"{ADMIN}/groups/{space_id}/invite").json()["invite"]
    assert "/#join-" in made["url"]
    # Asking again keeps the same link.
    assert admin.post(f"{ADMIN}/groups/{space_id}/invite").json()["invite"]["url"] == made["url"]
    assert admin.delete(f"{ADMIN}/groups/{space_id}/invite").json()["invite"] is None

    assert admin.delete(f"{ADMIN}/groups/{admin_world.aid.id}").status_code == 204
    db.expire_all()
    assert db.get(Space, admin_world.aid.id) is None
    actions = [e["action"] for e in admin.get(f"{ADMIN}/log").json()]
    assert actions[:4] == ["group_deleted", "invite_turned_off", "invite_made", "signed_in"]


def test_the_admin_log_cant_be_changed(admin: TestClient, db: Session) -> None:
    assert db.scalar(select(AdminLogEntry)) is not None
    with pytest.raises(DBAPIError):
        db.execute(update(AdminLogEntry).values(admin_name="Someone else"))
    db.rollback()
    with pytest.raises(DBAPIError):
        db.execute(delete(AdminLogEntry))
    db.rollback()


def test_make_admin_tool(admin_world: World, db: Session) -> None:
    said: list[str] = []
    assert make_admin.run(db, ["@Olive"], said.append)
    assert db.get(Account, admin_world.people["olive"].id).is_site_admin  # type: ignore[union-attr]
    assert make_admin.run(db, ["--remove", "olive"], said.append)
    assert not db.get(Account, admin_world.people["olive"].id).is_site_admin  # type: ignore[union-attr]
    assert not make_admin.run(db, ["nobody"], said.append)
    assert said[-1] == "There’s no @nobody."


# ─── Usage and features ─────────────────────────────────────────────────────


def test_activity_is_noted(client: TestClient, admin_world: World, db: Session) -> None:
    signed = client.post(
        f"{API}/auth/signin",
        json={"login": "olive", "password": PASSWORD, "client": "ios"},
        headers={"X-Client-Version": "0.21.0"},
    )
    assert signed.status_code == 200
    olive = admin_world.people["olive"].id
    rows = db.scalars(
        select(AccountActivity).where(
            AccountActivity.account_id == olive, AccountActivity.client == "ios"
        )
    ).all()
    assert len(rows) == 1 and rows[0].hours != 0

    token = signed.json()["token"]
    session = db.scalar(select(AuthSession).where(AuthSession.token_hash == hash_token(token)))
    assert session is not None and session.app_version == "0.21.0"

    # Using it later (after 5 minutes) notes a newer version.
    db.execute(update(AuthSession).values(last_used_at=datetime.now(UTC) - timedelta(minutes=10)))
    db.commit()
    client.get(
        f"{API}/me",
        headers={"Authorization": f"Bearer {token}", "X-Client-Version": "0.22.0"},
    )
    db.refresh(session)
    assert session.app_version == "0.22.0"


@pytest.mark.parametrize("span", ["day", "week", "month", "all"])
def test_usage_and_features(
    admin: TestClient, client: TestClient, admin_world: World, span: str
) -> None:
    usage = admin.get(f"{ADMIN}/usage", params={"range": span})
    assert usage.status_code == 200, usage.text
    u = usage.json()
    assert len(u["labels"]) == len(u["active"]) == len(u["new"])
    # The world signed all four in just now.
    assert u["active_today"] == 4
    assert u["people"] == 4
    assert {p["username"] for p in u["online"]} == {"leo", "maya", "grace", "olive"}
    assert len(u["when"]) == 7 and len(u["when"][0]) == 24

    features = admin.get(f"{ADMIN}/features", params={"range": span})
    assert features.status_code == 200, features.text
    f = features.json()
    events = next(x for x in f["features"] if x["key"] == "events")
    assert events["total"] == 6
    assert len(events["series"]) == len(f["labels"])
    assert f["profiles"]["people"] == 4


def test_lapsed(admin: TestClient, admin_world: World, db: Session) -> None:
    from app.admin.activity import today

    grace = admin_world.people["grace"].id
    db.execute(delete(AccountActivity).where(AccountActivity.account_id == grace))
    db.add(
        AccountActivity(account_id=grace, day=today() - timedelta(days=10), client="web", hours=1)
    )
    db.execute(
        update(AuthSession)
        .where(AuthSession.account_id == admin_world.people["grace"].id)
        .values(last_used_at=datetime.now(UTC) - timedelta(days=10))
    )
    db.commit()
    u = admin.get(f"{ADMIN}/usage").json()
    assert [p["username"] for p in u["lapsed_week"]] == ["grace"]


# ─── Infrastructure, overview and warnings ─────────────────────────────────


def test_infrastructure_without_aws(admin: TestClient) -> None:
    infra_page = admin.get(f"{ADMIN}/infrastructure")
    assert infra_page.status_code == 200, infra_page.text
    page = infra_page.json()
    assert page["aws_connected"] is False
    assert page["cost"]["available"] is False
    assert page["machine"]["disk_total"] > 0
    assert page["database_bytes"] > 0
    assert admin.post(f"{ADMIN}/infrastructure/refresh").status_code == 200


def test_overview_warns_when_the_worker_is_quiet(admin: TestClient, db: Session) -> None:
    kinds = [w["kind"] for w in admin.get(f"{ADMIN}/overview").json()["warnings"]]
    assert "worker" in kinds
    infra.note_worker_alive(db)
    kinds = [w["kind"] for w in admin.get(f"{ADMIN}/overview").json()["warnings"]]
    assert "worker" not in kinds


def test_server_errors_are_noted(db: Session, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(watch, "session_maker", lambda: db)
    watch.record_error("GET", "/api/v1/boom", 500, "ValueError: no")
    error = db.scalar(select(ServerError))
    assert error is not None and error.path == "/api/v1/boom"
    kinds = [w.kind for w in infra.warnings(db)]
    assert "errors" in kinds


def test_warning_emails_go_once_a_day(
    admin_world: World, db: Session, emails: list[EmailMessage]
) -> None:
    # The worker hasn't been seen: one warning, emailed to the one admin.
    assert alerts.check(db) == 1
    assert emails[0]["To"] == "Leo <leo@example.com>"
    assert "worker" in emails[0]["Subject"]
    # Not again within the day.
    assert alerts.check(db) == 0


def test_weekly_summary(admin_world: World, db: Session) -> None:
    lines = alerts.summary_lines(db)
    assert lines[0].startswith("Active people:")
