"""Live updates (Cycle 10): who hears about each change, and the connection.

The first tests listen on the test database's "live" channel, as each API
process does, and check who each message is for: never someone who can't
see the thing. The rest open the WebSocket itself.

The same world as test_events.py: Leo owns 14 Juniper Lane (private), where
Maya is an admin; Grace runs Eastside Mutual Aid (public), where Leo is a
member; Olive is in neither.
"""

import json
from collections.abc import Callable, Iterator

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session
from starlette.websockets import WebSocketDisconnect

from app.core.settings import get_settings
from app.events.models import Event
from app.live.hub import hub
from tests.event_world import SOON, World

Heard = list[tuple[set[str], dict]]


@pytest.fixture
def heard(db: Session, world: World) -> Iterator[Callable[[], Heard]]:
    """What has been sent on "live" since the last call: each message, and
    the usernames it's for."""
    url = make_url(get_settings().test_database_url).set(drivername="postgresql")
    names = {str(account.id): name for name, account in world.people.items()}
    with psycopg.connect(url.render_as_string(hide_password=False), autocommit=True) as conn:
        conn.execute("LISTEN live")

        def collect() -> Heard:
            found = []
            for note in conn.notifies(timeout=0.3):
                payload = json.loads(note.payload)
                found.append(({names.get(p, p) for p in payload["to"]}, payload["m"]))
            return found

        yield collect


def about(heard: Heard, kind: str) -> list[tuple[set[str], dict]]:
    return [(people, message) for people, message in heard if message["t"] == kind]


def new_event(client: TestClient, world: World, who: str, space, **fields) -> dict:
    body = {"title": "Game night", "starts_at": SOON.isoformat(), "time_zone": "America/New_York"}
    response = client.post(
        f"/api/v1/spaces/{space.id}/events", json={**body, **fields}, headers=world.auth(who)
    )
    assert response.status_code == 201, response.text
    return response.json()


# ─── Who hears about what ────────────────────────────────────────────────────


def test_a_new_group_event_reaches_the_group_only(client: TestClient, world: World, heard) -> None:
    heard()
    event = new_event(client, world, "maya", world.juniper)
    [(people, message)] = about(heard(), "event")
    assert people == {"leo", "maya"}  # not Grace or Olive
    assert message == {"t": "event", "event": event["id"], "space": str(world.juniper.id)}


def test_an_invite_only_event_reaches_only_whom_it_invites(
    client: TestClient, world: World, heard
) -> None:
    heard()
    olive = str(world.people["olive"].id)
    new_event(client, world, "maya", world.juniper, visibility="invite", invitees=[olive])
    [(people, _)] = about(heard(), "event")
    assert people == {"maya", "olive"}  # Leo owns the group, but wasn't invited


def test_a_public_event_reaches_its_group_not_everyone(
    client: TestClient, world: World, heard
) -> None:
    heard()
    new_event(client, world, "grace", world.aid, visibility="public")
    [(people, _)] = about(heard(), "event")
    assert people == {"grace", "leo"}


def test_an_answer_reaches_those_who_can_see_the_event(
    client: TestClient, world: World, heard
) -> None:
    heard()
    response = client.put(
        f"/api/v1/events/{world.meeting.id}/rsvp",
        json={"answer": "going"},
        headers=world.auth("leo"),
    )
    assert response.status_code == 200, response.text
    found = heard()
    [(people, message)] = about(found, "event")
    assert people == {"leo", "maya"} and message["event"] == str(world.meeting.id)
    assert ({"maya"}, {"t": "bell"}) in found  # Maya hosts it: her bell


def test_a_deleted_event_still_reaches_those_who_could_see_it(
    client: TestClient, world: World, heard
) -> None:
    heard()
    response = client.delete(f"/api/v1/events/{world.meeting.id}", headers=world.auth("maya"))
    assert response.status_code in (200, 204), response.text
    [(people, _)] = about(heard(), "event")
    assert people == {"leo", "maya"}


def test_reading_the_bell_tells_your_other_devices(client: TestClient, world: World, heard) -> None:
    new_event(client, world, "maya", world.juniper)
    heard()
    client.post("/api/v1/me/notifications/read-all", headers=world.auth("leo"))
    assert about(heard(), "bell") == [({"leo"}, {"t": "bell"})]


def test_asking_to_join_tells_the_group_and_whoever_asked(
    client: TestClient, world: World, db: Session, heard
) -> None:
    world.aid.joining = "request"
    db.commit()
    heard()
    response = client.post(f"/api/v1/spaces/{world.aid.id}/join", headers=world.auth("olive"))
    assert response.status_code < 300, response.text
    [(people, message)] = about(heard(), "space")
    assert people == {"grace", "leo", "olive"}
    assert message == {"t": "space", "space": str(world.aid.id)}


def test_signing_out_says_bye_to_that_sign_in(client: TestClient, world: World, heard) -> None:
    heard()
    client.post("/api/v1/auth/signout", headers=world.auth("leo"))
    [(people, message)] = about(heard(), "bye")
    assert people == {"leo"} and message["session"]


def test_nothing_is_sent_for_a_change_that_isnt_saved(world: World, db: Session, heard) -> None:
    heard()
    db.add(Event(space_id=world.juniper.id, title="Never", starts_at=SOON, time_zone="UTC"))
    db.flush()
    db.rollback()
    assert heard() == []


def test_a_task_change_reaches_the_group(client: TestClient, world: World, heard) -> None:
    made = client.post(
        f"/api/v1/spaces/{world.juniper.id}/task-lists",
        json={"name": "Chores"},
        headers=world.auth("maya"),
    ).json()
    [(people, message)] = about(heard(), "tasks")
    assert people == {"leo", "maya"}
    assert message == {"t": "tasks", "list": made["id"], "space": str(world.juniper.id)}
    task = client.post(
        f"/api/v1/task-lists/{made['id']}/tasks",
        json={"text": "Bins out", "assignees": [str(world.people["leo"].id)]},
        headers=world.auth("maya"),
    ).json()
    found = heard()
    assert [people for people, _ in about(found, "tasks")] == [{"leo", "maya"}]
    assert ({"leo"}, {"t": "bell"}) in found  # asked to do it
    client.put(f"/api/v1/tasks/{task['id']}/me", json={"answer": "yes"}, headers=world.auth("leo"))
    assert [people for people, _ in about(heard(), "tasks")] == [{"leo", "maya"}]
    client.delete(f"/api/v1/task-lists/{made['id']}", headers=world.auth("maya"))
    assert [people for people, _ in about(heard(), "tasks")] == [{"leo", "maya"}]


def test_your_own_list_reaches_only_you(client: TestClient, world: World, heard) -> None:
    mine = client.get("/api/v1/me/task-list", headers=world.auth("leo")).json()
    heard()
    client.post(
        f"/api/v1/task-lists/{mine['id']}/tasks",
        json={"text": "Dentist"},
        headers=world.auth("leo"),
    )
    assert about(heard(), "tasks") == [({"leo"}, {"t": "tasks", "list": mine["id"], "space": None})]


# ─── The connection ──────────────────────────────────────────────────────────


def closed_with(client: TestClient, first: dict | None = None, **kwargs) -> int:
    """How the connection ends: its close code, after the `first` message (if any)."""
    with (
        pytest.raises(WebSocketDisconnect) as closed,
        client.websocket_connect("/api/v1/live", **kwargs) as socket,
    ):
        if first is not None:
            assert socket.receive_json() == first
        socket.receive_json()
    return closed.value.code


def test_the_connection_needs_you_signed_in(client: TestClient, world: World) -> None:
    bye = {"t": "bye"}  # first, for the app, which can't read close codes
    assert closed_with(client, bye) == 4401
    assert closed_with(client, bye, headers={"Authorization": "Bearer nonsense"}) == 4401


def test_another_site_cant_open_one(client: TestClient, world: World) -> None:
    headers = {**world.auth("leo"), "Origin": "https://elsewhere.example"}
    assert closed_with(client, headers=headers) == 4403


def test_messages_reach_only_their_people(client: TestClient, world: World) -> None:
    leo, maya = str(world.people["leo"].id), str(world.people["maya"].id)
    with client.websocket_connect("/api/v1/live", headers=world.auth("leo")) as socket:
        assert socket.receive_json() == {"t": "hello"}
        assert hub.count() == 1
        client.portal.call(hub.deliver, {"to": [maya], "m": {"t": "bell"}})
        client.portal.call(hub.deliver, {"to": [leo], "m": {"t": "space", "space": "s1"}})
        assert socket.receive_json() == {"t": "space", "space": "s1"}  # not Maya's bell
    assert hub.count() == 0


def test_signing_out_closes_that_sign_ins_connection(client: TestClient, world: World) -> None:
    leo = str(world.people["leo"].id)
    with client.websocket_connect("/api/v1/live", headers=world.auth("leo")) as socket:
        socket.receive_json()
        [connection] = hub.by_person[leo]
        client.portal.call(hub.deliver, {"to": [leo], "m": {"t": "bye", "session": "another"}})
        assert hub.count() == 1  # another of Leo's sign-ins: this one stays
        bye = {"t": "bye", "session": connection.session_id}
        client.portal.call(hub.deliver, {"to": [leo], "m": bye})
        assert socket.receive_json() == {"t": "bye"}
        with pytest.raises(WebSocketDisconnect) as closed:
            socket.receive_json()
        assert closed.value.code == 4401
