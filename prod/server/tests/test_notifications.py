"""Notifications (Cycle 9): who hears about what, who doesn't, the bell's API,
settings, muting, iPhones, and the worker. The same world as test_events.py:
Leo owns 14 Juniper Lane (private), where Maya is an admin; Grace runs
Eastside Mutual Aid (public), where Leo is a member; Olive is in neither."""

import json
from datetime import UTC, datetime, timedelta

import httpx
import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.events.models import Event
from app.notifications import delivery
from app.notifications.models import Device, Job, Notification
from app.notifications.notify import UNDO_GRACE
from app.notifications.text import when
from tests.event_world import SOON, World, rsvp

NEW = {
    "title": "Game night",
    "starts_at": (SOON + timedelta(days=1)).isoformat(),
    "ends_at": (SOON + timedelta(days=1, hours=3)).isoformat(),
    "time_zone": "America/New_York",
}
TOKEN = "ab" * 32  # an Apple device token's shape: 64 hex digits


def create(client: TestClient, world: World, who: str, space, **fields):
    response = client.post(
        f"/api/v1/spaces/{space.id}/events", json={**NEW, **fields}, headers=world.auth(who)
    )
    assert response.status_code == 201, response.text
    return response.json()


def patch(client: TestClient, world: World, who: str, event: Event | dict, **fields):
    event_id = event["id"] if isinstance(event, dict) else event.id
    current = client.get(f"/api/v1/events/{event_id}", headers=world.auth(who)).json()
    response = client.patch(
        f"/api/v1/events/{event_id}",
        json={"version": current["version"], **fields},
        headers=world.auth(who),
    )
    assert response.status_code == 200, response.text
    return response.json()


def bell(client: TestClient, world: World, who: str) -> list[dict]:
    response = client.get("/api/v1/me/notifications", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()["lines"]


def texts(client: TestClient, world: World, who: str) -> list[str]:
    return [line["text"] for line in bell(client, world, who)]


def unread(client: TestClient, world: World, who: str) -> int:
    response = client.get("/api/v1/me/notifications/unread-count", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()["count"]


def jobs_for(db: Session, world: World, who: str) -> list[Job]:
    db.expire_all()
    return list(
        db.scalars(
            select(Job)
            .join(Notification)
            .where(Notification.account_id == world.people[who].id)
            .order_by(Job.kind)
        )
    )


def add_phone(client: TestClient, world: World, who: str, token: str = TOKEN) -> None:
    response = client.put(
        "/api/v1/me/devices",
        json={"token": token, "environment": "production", "app_version": "0.9.0"},
        headers=world.auth(who),
    )
    assert response.status_code == 204, response.text


# ─── A new event ─────────────────────────────────────────────────────────────


def test_a_new_event_tells_the_group(client: TestClient, world: World) -> None:
    event = create(client, world, "maya", world.juniper)
    lines = bell(client, world, "leo")
    assert len(lines) == 1
    line = lines[0]
    assert line["kind"] == "event_added"
    assert line["text"].startswith("Maya added “Game night” to 14 Juniper Lane · ")
    assert line["event_id"] == event["id"]
    assert line["space"]["name"] == "14 Juniper Lane"
    assert [a["username"] for a in line["actors"]] == ["maya"]
    assert line["read"] is False and line["needs_you"] is True
    assert bell(client, world, "maya") == []  # not about your own actions
    assert bell(client, world, "olive") == [] and bell(client, world, "grace") == []


def test_a_public_groups_event_tells_only_its_members(client: TestClient, world: World) -> None:
    create(client, world, "leo", world.aid, visibility="public")
    assert len(bell(client, world, "grace")) == 1
    assert bell(client, world, "olive") == []  # could see it, but isn't in the group


def test_an_invite_only_event_tells_only_whom_it_invites(client: TestClient, world: World) -> None:
    create(
        client,
        world,
        "leo",
        world.juniper,
        visibility="invite",
        invitees=[str(world.people["olive"].id)],
    )
    assert bell(client, world, "maya") == []  # in the group, but can't see it
    [line] = bell(client, world, "olive")
    assert line["kind"] == "event_invited"
    assert line["text"].startswith("Leo invited you to “Game night” · ")


def test_a_calendar_entry_tells_no_one(client: TestClient, world: World) -> None:
    create(client, world, "maya", world.juniper, kind="entry", title="Bins out")
    assert bell(client, world, "leo") == []


def test_muting_a_group_quiets_new_events_but_not_invitations(
    client: TestClient, world: World
) -> None:
    response = client.put(
        f"/api/v1/spaces/{world.juniper.id}/mute", json={"muted": True}, headers=world.auth("leo")
    )
    assert response.status_code == 200 and response.json() == {"muted": True}
    space = client.get(f"/api/v1/spaces/{world.juniper.id}", headers=world.auth("leo")).json()
    assert space["muted"] is True
    create(client, world, "maya", world.juniper)
    assert bell(client, world, "leo") == []
    create(client, world, "maya", world.juniper, invitees=[str(world.people["leo"].id)])
    assert [line["kind"] for line in bell(client, world, "leo")] == ["event_invited"]


def test_only_members_mute_a_group(client: TestClient, world: World) -> None:
    mute = {"muted": True}
    url = f"/api/v1/spaces/{world.juniper.id}/mute"
    assert client.put(url, json=mute).status_code == 401
    assert client.put(url, json=mute, headers=world.auth("olive")).status_code == 404  # private
    aid = f"/api/v1/spaces/{world.aid.id}/mute"
    assert client.put(aid, json=mute, headers=world.auth("olive")).status_code == 403  # public


# ─── Invitations and co-hosts, when editing ──────────────────────────────────


def test_adding_people_to_an_event_tells_them(client: TestClient, world: World) -> None:
    patch(
        client,
        world,
        "maya",
        world.meeting,
        invitees=[str(world.people["olive"].id)],
        cohosts=[str(world.people["leo"].id)],
    )
    assert [line["kind"] for line in bell(client, world, "olive")] == ["event_invited"]
    [line] = bell(client, world, "leo")
    assert line["kind"] == "cohost_added"
    assert line["text"] == "Maya made you a co-host of “House meeting”"
    # Saving again with the same people tells no one again.
    patch(client, world, "maya", world.meeting, invitees=[str(world.people["olive"].id)])
    assert len(bell(client, world, "olive")) == 1


# ─── Changes to an event you're going to ─────────────────────────────────────


def test_a_new_time_tells_those_coming(client: TestClient, world: World) -> None:
    rsvp(client, world, "leo", world.meeting, "maybe")
    later = SOON + timedelta(days=2)
    patch(client, world, "maya", world.meeting, starts_at=later.isoformat(), ends_at=None)
    [line] = [li for li in bell(client, world, "leo") if li["kind"] == "event_changed"]
    assert line["text"].startswith("Maya moved “House meeting” to ")
    # Maya hears Leo's answer, but not about her own change.
    assert [li["kind"] for li in bell(client, world, "maya")] == ["rsvp"]


def test_a_new_place_tells_those_coming_but_not_those_who_cant_go(
    client: TestClient, world: World
) -> None:
    rsvp(client, world, "leo", world.meeting, "no")
    patch(client, world, "leo", world.meeting, location="The porch")
    maya = [li["text"] for li in bell(client, world, "maya") if li["kind"] == "event_changed"]
    assert maya == ["Leo changed where “House meeting” is: The porch"]

    rsvp(client, world, "leo", world.meeting, "going")
    patch(client, world, "maya", world.meeting, title="House meeting!")  # not time or place
    assert not [li for li in bell(client, world, "leo") if li["kind"] == "event_changed"]


def test_cancelling_tells_those_coming_after_a_moment_for_undo(
    client: TestClient, world: World, db: Session
) -> None:
    rsvp(client, world, "leo", world.meeting, "going")
    deleted = client.delete(f"/api/v1/events/{world.meeting.id}", headers=world.auth("maya"))
    assert deleted.status_code == 204
    [line] = [li for li in bell(client, world, "leo") if li["kind"] == "event_cancelled"]
    assert line["text"].startswith("Maya cancelled “House meeting” (")
    [email] = jobs_for(db, world, "leo")
    assert email.run_at > datetime.now(UTC) + UNDO_GRACE - timedelta(seconds=5)

    restored = client.post(f"/api/v1/events/{world.meeting.id}/restore", headers=world.auth("maya"))
    assert restored.status_code == 200
    assert not [li for li in bell(client, world, "leo") if li["kind"] == "event_cancelled"]
    assert jobs_for(db, world, "leo") == []  # its email went with it


def test_a_spot_opening_tells_whoever_moves_up(client: TestClient, world: World) -> None:
    # Coat sorting: room for 2, Grace going.
    assert rsvp(client, world, "leo", world.sorting, "going").status_code == 200
    assert rsvp(client, world, "olive", world.sorting, "waitlist").status_code == 200
    rsvp(client, world, "leo", world.sorting, "no")
    [line] = bell(client, world, "olive")
    assert line["kind"] == "waitlist_promoted"
    assert line["text"].startswith("You’re in: a spot opened at “Coat sorting party”")
    assert line["actors"] == []


def test_more_room_tells_whoever_moves_up(client: TestClient, world: World) -> None:
    rsvp(client, world, "leo", world.sorting, "going")
    rsvp(client, world, "olive", world.sorting, "waitlist")
    patch(client, world, "grace", world.sorting, capacity=3)
    assert [line["kind"] for line in bell(client, world, "olive")] == ["waitlist_promoted"]


# ─── Answers (bell only, grouped) ────────────────────────────────────────────


def test_answers_group_into_one_line_for_the_host(
    client: TestClient, world: World, db: Session
) -> None:
    for who in ["leo", "olive", "maya"]:
        assert rsvp(client, world, who, world.pantry, "going").status_code == 200
    [line] = bell(client, world, "grace")
    assert line["kind"] == "rsvp"
    assert line["text"] == "Maya and 2 others are going to “Saturday free pantry”"
    assert [a["username"] for a in line["actors"]] == ["maya", "olive", "leo"]
    assert line["actor_count"] == 3 and len(line["ids"]) == 3
    assert line["needs_you"] is False
    assert jobs_for(db, world, "grace") == []  # bell only: no email, no push
    assert unread(client, world, "grace") == 1

    rsvp(client, world, "leo", world.pantry, "maybe")
    texts_now = texts(client, world, "grace")
    assert texts_now[0] == "Leo might go to “Saturday free pantry”"
    assert len(texts_now) == 2


def test_two_answers_name_both(client: TestClient, world: World) -> None:
    rsvp(client, world, "leo", world.pantry, "going")
    rsvp(client, world, "olive", world.pantry, "going")
    assert texts(client, world, "grace") == ["Olive and Leo are going to “Saturday free pantry”"]


def test_answers_more_than_three_days_apart_are_separate_lines(
    client: TestClient, world: World, db: Session
) -> None:
    rsvp(client, world, "leo", world.pantry, "going")
    db.execute(update(Notification).values(created_at=datetime.now(UTC) - timedelta(days=4)))
    db.commit()
    rsvp(client, world, "olive", world.pantry, "going")
    assert texts(client, world, "grace") == [
        "Olive is going to “Saturday free pantry”",
        "Leo is going to “Saturday free pantry”",
    ]
    assert unread(client, world, "grace") == 2


def test_hosts_who_want_everything_get_answers_pushed(
    client: TestClient, world: World, db: Session
) -> None:
    add_phone(client, world, "grace")
    settings = client.patch(
        "/api/v1/me/notification-settings", json={"push": "all"}, headers=world.auth("grace")
    )
    assert settings.json() == {"email": "on", "push": "all", "messages": "on"}
    rsvp(client, world, "leo", world.pantry, "going")
    assert [j.kind for j in jobs_for(db, world, "grace")] == ["push"]  # still no email


# ─── Joining a group ─────────────────────────────────────────────────────────


def test_asking_to_join_tells_who_can_say_yes(
    client: TestClient, world: World, db: Session
) -> None:
    world.aid.joining = "request"
    db.commit()
    url = f"/api/v1/spaces/{world.aid.id}/join"
    assert client.post(url, headers=world.auth("olive")).status_code == 200
    assert texts(client, world, "grace") == ["Olive asked to join Eastside Mutual Aid"]
    assert bell(client, world, "leo") == []  # a member, but can't say yes

    accept = f"/api/v1/spaces/{world.aid.id}/join-requests/{world.people['olive'].id}/accept"
    assert client.post(accept, headers=world.auth("grace")).status_code == 200
    assert texts(client, world, "olive") == ["You’re in Eastside Mutual Aid"]


# ─── The bell's API ──────────────────────────────────────────────────────────


def test_the_bell_needs_you_signed_in(client: TestClient) -> None:
    assert client.get("/api/v1/me/notifications").status_code == 401
    assert client.get("/api/v1/me/notifications/unread-count").status_code == 401
    assert client.post("/api/v1/me/notifications/read", json={"ids": []}).status_code == 401
    assert client.post("/api/v1/me/notifications/read-all").status_code == 401


def test_marking_a_line_read(client: TestClient, world: World) -> None:
    for who in ["leo", "olive"]:
        rsvp(client, world, who, world.pantry, "going")
    create(client, world, "leo", world.aid)
    lines = bell(client, world, "grace")
    assert unread(client, world, "grace") == 2
    grouped = next(li for li in lines if li["kind"] == "rsvp")
    response = client.post(
        "/api/v1/me/notifications/read", json={"ids": grouped["ids"]}, headers=world.auth("grace")
    )
    assert response.json() == {"count": 1}
    assert next(li for li in bell(client, world, "grace") if li["kind"] == "rsvp")["read"] is True


def test_you_cant_mark_someone_elses_read(client: TestClient, world: World) -> None:
    create(client, world, "maya", world.juniper)
    [line] = bell(client, world, "leo")
    client.post(
        "/api/v1/me/notifications/read", json={"ids": line["ids"]}, headers=world.auth("maya")
    )
    assert unread(client, world, "leo") == 1


def test_marking_all_read(client: TestClient, world: World) -> None:
    create(client, world, "maya", world.juniper)
    create(client, world, "maya", world.juniper, title="Movie night")
    assert unread(client, world, "leo") == 2
    response = client.post("/api/v1/me/notifications/read-all", headers=world.auth("leo"))
    assert response.json() == {"count": 0}
    assert unread(client, world, "leo") == 0


def test_the_bell_comes_in_pages(client: TestClient, world: World, db: Session) -> None:
    for n in range(32):
        create(client, world, "maya", world.juniper, title=f"Event {n}")
    first = client.get("/api/v1/me/notifications", headers=world.auth("leo")).json()
    assert len(first["lines"]) == 30 and first["next"]
    assert first["lines"][0]["text"].startswith("Maya added “Event 31”")
    rest = client.get(
        "/api/v1/me/notifications", params={"until": first["next"]}, headers=world.auth("leo")
    ).json()
    assert [li["text"].split("”")[0] for li in rest["lines"]] == [
        "Maya added “Event 1",
        "Maya added “Event 0",
    ]
    assert rest["next"] is None


# ─── Settings ────────────────────────────────────────────────────────────────


def test_settings_start_with_email_on(client: TestClient, world: World) -> None:
    response = client.get("/api/v1/me/notification-settings", headers=world.auth("leo"))
    assert response.json() == {"email": "on", "push": "needs", "messages": "on"}
    assert client.get("/api/v1/me/notification-settings").status_code == 401


def test_email_goes_to_those_who_want_it(client: TestClient, world: World, db: Session) -> None:
    create(client, world, "maya", world.juniper)
    assert [j.kind for j in jobs_for(db, world, "leo")] == ["email"]  # no phone, so no push

    off = client.patch(
        "/api/v1/me/notification-settings", json={"email": "off"}, headers=world.auth("leo")
    )
    assert off.json() == {"email": "off", "push": "needs", "messages": "on"}
    create(client, world, "maya", world.juniper, title="Movie night")
    assert len(jobs_for(db, world, "leo")) == 1  # nothing new
    bad = client.patch(
        "/api/v1/me/notification-settings", json={"email": "weekly"}, headers=world.auth("leo")
    )
    assert bad.status_code == 422


# ─── iPhones ─────────────────────────────────────────────────────────────────


def test_a_phone_gets_pushes_until_it_signs_out(
    client: TestClient, world: World, db: Session
) -> None:
    add_phone(client, world, "leo")
    create(client, world, "maya", world.juniper)
    assert [j.kind for j in jobs_for(db, world, "leo")] == ["email", "push"]

    signout = client.post("/api/v1/auth/signout", headers=world.auth("leo"))
    assert signout.status_code == 204
    assert db.scalars(select(Device)).all() == []
    create(client, world, "maya", world.juniper, title="Movie night")
    assert [j.kind for j in jobs_for(db, world, "leo")] == ["email", "email", "push"]


def test_a_phone_belongs_to_whoever_signed_in_last(
    client: TestClient, world: World, db: Session
) -> None:
    add_phone(client, world, "leo")
    add_phone(client, world, "maya")  # Maya signs in on Leo's phone
    [device] = db.scalars(select(Device)).all()
    db.refresh(device)
    assert device.session.account_id == world.people["maya"].id


def test_only_you_turn_your_phone_off(client: TestClient, world: World, db: Session) -> None:
    add_phone(client, world, "leo")
    url = f"/api/v1/me/devices/{TOKEN}"
    assert client.delete(url, headers=world.auth("maya")).status_code == 404
    assert client.delete(url).status_code == 401
    assert client.delete(url, headers=world.auth("leo")).status_code == 204
    assert db.scalars(select(Device)).all() == []


def test_a_device_token_must_look_like_one(client: TestClient, world: World) -> None:
    body = {"token": "not hex!", "environment": "production"}
    assert client.put("/api/v1/me/devices", json=body, headers=world.auth("leo")).status_code == 422
    body = {"token": TOKEN, "environment": "staging"}
    assert client.put("/api/v1/me/devices", json=body, headers=world.auth("leo")).status_code == 422
    assert client.put("/api/v1/me/devices", json=body).status_code == 401


# ─── The worker ──────────────────────────────────────────────────────────────


def test_the_worker_sends_due_jobs(client: TestClient, world: World, db: Session) -> None:
    sent = []

    def email(db: Session, notification: Notification) -> str:
        sent.append(notification.text)
        return "sent"

    create(client, world, "maya", world.juniper)
    assert delivery.run_due(db, {"email": email, "push": delivery.not_set_up}) == 1
    assert sent == [bell(client, world, "leo")[0]["text"]]
    [job] = jobs_for(db, world, "leo")
    assert job.outcome == "sent" and job.done_at is not None and job.tries == 1
    assert delivery.run_due(db) == 0  # nothing left


def test_the_worker_skips_what_isnt_set_up(client: TestClient, world: World, db: Session) -> None:
    create(client, world, "maya", world.juniper)
    delivery.run_due(db)
    [job] = jobs_for(db, world, "leo")
    assert job.outcome == "skipped"


def test_the_worker_waits_for_a_cancellations_undo_time(
    client: TestClient, world: World, db: Session
) -> None:
    rsvp(client, world, "leo", world.meeting, "going")
    client.delete(f"/api/v1/events/{world.meeting.id}", headers=world.auth("maya"))
    assert delivery.run_due(db) == 0


@pytest.mark.parametrize("failures", [1, 5])
def test_the_worker_tries_again_then_gives_up(
    client: TestClient, world: World, db: Session, failures: int
) -> None:
    def broken(db: Session, notification: Notification) -> str:
        raise ConnectionError("no answer")

    create(client, world, "maya", world.juniper)
    for _ in range(failures):
        db.execute(update(Job).values(run_at=datetime.now(UTC) - timedelta(seconds=1)))
        db.commit()
        delivery.run_due(db, {"email": broken, "push": broken})
    [job] = jobs_for(db, world, "leo")
    assert job.tries == failures
    assert job.last_error == "ConnectionError: no answer"
    if failures == 1:
        assert job.done_at is None and job.run_at > datetime.now(UTC) + timedelta(seconds=50)
    else:
        assert job.outcome == "failed" and job.done_at is not None


def test_the_worker_tidies_old_rows(client: TestClient, world: World, db: Session) -> None:
    create(client, world, "maya", world.juniper)
    delivery.run_due(db)
    long_ago = datetime.now(UTC) - timedelta(days=100)
    db.execute(update(Job).values(done_at=long_ago))
    db.execute(update(Notification).values(created_at=long_ago))
    db.commit()
    delivery.tidy(db)
    assert db.scalars(select(Notification)).all() == []
    assert db.scalars(select(Job)).all() == []


# ─── The words ───────────────────────────────────────────────────────────────


def test_times_are_in_the_events_own_time_zone() -> None:
    event = Event(
        starts_at=datetime(2026, 12, 13, 0, 0, tzinfo=UTC),
        time_zone="America/Chicago",
        all_day=False,
    )
    assert when(event, now=datetime(2026, 12, 1, tzinfo=UTC)) == "Sat, Dec 12, 6 pm"
    event.starts_at = datetime(2026, 12, 13, 0, 30, tzinfo=UTC)
    assert when(event, now=datetime(2026, 12, 1, tzinfo=UTC)) == "Sat, Dec 12, 6:30 pm"
    assert when(event, now=datetime(2025, 12, 1, tzinfo=UTC)) == "Sat, Dec 12, 2026, 6:30 pm"
    event.all_day = True
    assert when(event, now=datetime(2026, 12, 1, tzinfo=UTC)) == "Sat, Dec 12"


# ─── Email ───────────────────────────────────────────────────────────────────


class FakeSMTP:
    """Stands in for smtplib.SMTP: keeps what would have been sent."""

    sent: list = []
    logins: list = []

    def __init__(self, host: str, port: int, timeout: float) -> None:
        self.address = (host, port)

    def __enter__(self):
        return self

    def __exit__(self, *_) -> None:
        pass

    def starttls(self, context) -> None:
        pass

    def login(self, username: str, password: str) -> None:
        FakeSMTP.logins.append(username)

    def send_message(self, message) -> None:
        FakeSMTP.sent.append(message)


@pytest.fixture
def smtp(monkeypatch: pytest.MonkeyPatch):
    from app.core.settings import get_settings
    from app.notifications import mail

    FakeSMTP.sent, FakeSMTP.logins = [], []
    monkeypatch.setattr(mail.smtplib, "SMTP", FakeSMTP)
    settings = get_settings()
    for name, value in {
        "smtp_host": "mailpit",
        "smtp_port": 1025,
        "smtp_username": "",
        "public_url": "https://testing.threeden.com",
    }.items():
        monkeypatch.setattr(settings, name, value)
    return FakeSMTP


def test_an_email_says_what_happened_and_links_to_it(
    client: TestClient, world: World, db: Session, smtp
) -> None:
    event = create(client, world, "maya", world.juniper)
    assert delivery.run_due(db) == 1
    [message] = smtp.sent
    assert message["To"] == "Leo <leo@example.com>"
    assert message["Subject"].startswith("Maya added “Game night” to 14 Juniper Lane · ")
    assert message["Auto-Submitted"] == "auto-generated"
    text = message.get_body(("plain",)).get_content()
    page = message.get_body(("html",)).get_content()
    url = f"https://testing.threeden.com/#event-{event['id']}"
    assert f"Open the event: {url}" in text
    assert f'href="{url}"' in page
    assert "you’re in 14 Juniper Lane on 3den" in text
    assert "https://testing.threeden.com/#account-notifications" in text
    assert "don’t reply" in text and "don’t reply" in page
    [job] = jobs_for(db, world, "leo")
    assert job.outcome == "sent"


def test_an_emails_html_shows_odd_titles_safely(
    client: TestClient, world: World, db: Session, smtp
) -> None:
    create(client, world, "maya", world.juniper, title="<b>Cake</b> & co")
    delivery.run_due(db)
    page = smtp.sent[0].get_body(("html",)).get_content()
    assert "&lt;b&gt;Cake&lt;/b&gt; &amp; co" in page
    assert "<b>Cake</b>" not in page


def test_a_join_request_email_leads_to_the_members(
    client: TestClient, world: World, db: Session, smtp
) -> None:
    world.aid.joining = "request"
    db.commit()
    client.post(f"/api/v1/spaces/{world.aid.id}/join", headers=world.auth("olive"))
    delivery.run_due(db)
    [message] = smtp.sent
    text = message.get_body(("plain",)).get_content()
    assert f"#settings-{world.aid.id}--members" in text
    assert "you help run Eastside Mutual Aid" in text


def test_no_email_once_you_turn_them_off(
    client: TestClient, world: World, db: Session, smtp
) -> None:
    create(client, world, "maya", world.juniper)
    client.patch(
        "/api/v1/me/notification-settings", json={"email": "off"}, headers=world.auth("leo")
    )
    delivery.run_due(db)  # made before he turned them off, sent after
    assert smtp.sent == []
    assert jobs_for(db, world, "leo")[0].outcome == "skipped"


def test_with_a_password_the_email_signs_in_first(
    client: TestClient, world: World, db: Session, smtp, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.settings import get_settings

    monkeypatch.setattr(get_settings(), "smtp_username", "AKIAEXAMPLE")
    create(client, world, "maya", world.juniper)
    delivery.run_due(db)
    assert smtp.logins == ["AKIAEXAMPLE"] and len(smtp.sent) == 1


# ─── Pushes, through a pretend Apple (push.py) ───────────────────────────────


class FakeApple:
    """Answers like Apple's push service: 200, or what `answers` says for a
    token. Keeps what it was sent."""

    def __init__(self) -> None:
        self.sent: list[httpx.Request] = []
        self.answers: dict[str, tuple[int, str]] = {}

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.sent.append(request)
        token = request.url.path.rsplit("/", 1)[-1]
        status, reason = self.answers.get(token, (200, ""))
        return httpx.Response(status, json={"reason": reason} if reason else None)


@pytest.fixture
def apple(monkeypatch: pytest.MonkeyPatch):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    from app.core.settings import get_settings
    from app.notifications import push

    key = ec.generate_private_key(ec.SECP256R1())
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    one_line = "".join(line for line in pem.splitlines() if "-----" not in line)
    settings = get_settings()
    for name, value in {
        "apns_key": one_line,  # as Parameter Store has it
        "apns_key_id": "ABC123DEFG",
        "apns_team_id": "TEAM123456",
        "smtp_host": "",  # emails skipped: only pushes here
    }.items():
        monkeypatch.setattr(settings, name, value)
    fake = FakeApple()
    monkeypatch.setattr(push, "_client", httpx.Client(transport=httpx.MockTransport(fake)))
    push.forget_pass()
    fake.public_key = key.public_key()
    return fake


def test_a_push_goes_to_apple_signed_with_the_key(
    client: TestClient, world: World, db: Session, apple
) -> None:
    add_phone(client, world, "leo")
    event = create(client, world, "maya", world.juniper)
    delivery.run_due(db)
    [request] = apple.sent
    assert str(request.url) == f"https://api.push.apple.com/3/device/{TOKEN}"
    assert request.headers["apns-topic"] == "com.threeden.Threeden"
    assert request.headers["apns-push-type"] == "alert"
    signed = request.headers["authorization"].removeprefix("bearer ")
    claims = jwt.decode(signed, apple.public_key, algorithms=["ES256"])
    assert claims["iss"] == "TEAM123456"
    assert jwt.get_unverified_header(signed)["kid"] == "ABC123DEFG"
    body = json.loads(request.content)
    assert body["aps"]["alert"]["body"].startswith("Maya added “Game night” to 14 Juniper Lane")
    assert body["aps"]["badge"] == 1
    assert body["aps"]["thread-id"] == str(world.juniper.id)
    assert body["event_id"] == event["id"] and body["kind"] == "event_added"
    [line] = bell(client, world, "leo")
    assert body["id"] == line["id"]
    push_jobs = [j for j in jobs_for(db, world, "leo") if j.kind == "push"]
    assert [j.outcome for j in push_jobs] == ["sent"]


def test_a_phone_run_from_xcode_uses_apples_sandbox(
    client: TestClient, world: World, db: Session, apple
) -> None:
    client.put(
        "/api/v1/me/devices",
        json={"token": TOKEN, "environment": "sandbox"},
        headers=world.auth("leo"),
    )
    create(client, world, "maya", world.juniper)
    delivery.run_due(db)
    assert apple.sent[0].url.host == "api.sandbox.push.apple.com"


def test_the_signed_pass_is_reused(client: TestClient, world: World, db: Session, apple) -> None:
    add_phone(client, world, "leo")
    create(client, world, "maya", world.juniper)
    create(client, world, "maya", world.juniper, title="Movie night")
    delivery.run_due(db)
    first, second = apple.sent
    assert first.headers["authorization"] == second.headers["authorization"]


def test_a_deleted_apps_phone_is_forgotten(
    client: TestClient, world: World, db: Session, apple
) -> None:
    add_phone(client, world, "leo")
    apple.answers[TOKEN] = (410, "Unregistered")
    create(client, world, "maya", world.juniper)
    delivery.run_due(db)
    db.expire_all()
    assert db.scalars(select(Device)).all() == []
    push_jobs = [j for j in jobs_for(db, world, "leo") if j.kind == "push"]
    assert [j.outcome for j in push_jobs] == ["skipped"]


def test_when_apple_is_down_the_push_tries_again(
    client: TestClient, world: World, db: Session, apple
) -> None:
    add_phone(client, world, "leo")
    apple.answers[TOKEN] = (503, "ServiceUnavailable")
    create(client, world, "maya", world.juniper)
    delivery.run_due(db)
    [job] = [j for j in jobs_for(db, world, "leo") if j.kind == "push"]
    assert job.done_at is None and job.tries == 1
    assert "503 ServiceUnavailable" in job.last_error


def test_no_push_key_means_no_push(
    client: TestClient, world: World, db: Session, apple, monkeypatch: pytest.MonkeyPatch
) -> None:
    from app.core.settings import get_settings

    monkeypatch.setattr(get_settings(), "apns_key", "")
    add_phone(client, world, "leo")
    create(client, world, "maya", world.juniper)
    delivery.run_due(db)
    assert apple.sent == []
    [job] = [j for j in jobs_for(db, world, "leo") if j.kind == "push"]
    assert job.outcome == "skipped"


def test_the_key_works_as_one_line_or_as_the_file() -> None:
    from app.notifications.push import key_pem

    pem = "-----BEGIN PRIVATE KEY-----\nAAAA\n-----END PRIVATE KEY-----\n"
    assert key_pem(pem) == pem
    assert key_pem("A" * 70) == (
        f"-----BEGIN PRIVATE KEY-----\n{'A' * 64}\n{'A' * 6}\n-----END PRIVATE KEY-----\n"
    )
