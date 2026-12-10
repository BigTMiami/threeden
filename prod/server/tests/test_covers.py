"""Small cover pictures and event covers (Cycle 18).

The same world as test_events.py: Leo owns 14 Juniper Lane (private), where
Maya is an admin; Grace runs Eastside Mutual Aid. Olive is in neither.
Storage is a FakeStorage, as in test_files.py.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.files import tidy
from app.files.models import StoredFile
from app.files.storage import FakeStorage, get_storage
from app.main import app
from tests.event_world import SOON, World
from tests.test_files import MB, _key, setup, upload

API = "/api/v1"


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeStorage]:
    """Storage that only remembers sizes (as in test_files.py)."""
    storage = FakeStorage()
    app.dependency_overrides[get_storage] = lambda: storage
    monkeypatch.setattr(tidy, "get_storage", lambda: storage)
    yield storage
    app.dependency_overrides.pop(get_storage, None)


def _photo(
    client: TestClient, world: World, fake: FakeStorage, who: str, kind: str, space=None
) -> dict:
    """Upload a cover picture: `kind` is "cover" (a group's) or "event-covers"."""
    space = space or world.juniper
    made = client.post(
        f"{API}/spaces/{space.id}/{kind}/uploads",
        json={"name": "photo.jpg", "size": MB, "type": "image/jpeg"},
        headers=world.auth(who),
    )
    assert made.status_code == 201, made.text
    photo = made.json()["file"]
    fake.objects[_key(photo)] = MB
    done = client.post(f"{API}/files/{photo['id']}/done", headers=world.auth(who))
    assert done.status_code == 200, done.text
    return photo


def _new_event(client: TestClient, world: World, who: str, **fields):
    body = {
        "title": "Porch party",
        "starts_at": SOON.isoformat(),
        "time_zone": "America/Chicago",
        **fields,
    }
    return client.post(
        f"{API}/spaces/{world.juniper.id}/events", json=body, headers=world.auth(who)
    )


def _change(client: TestClient, world: World, who: str, event: dict, **fields):
    body = {"version": event["version"], **fields}
    return client.patch(f"{API}/events/{event['id']}", json=body, headers=world.auth(who))


# ─── A group's small picture ────────────────────────────────────────────────


def test_a_group_cover_with_its_small_square(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    url = f"{API}/spaces/{world.juniper.id}/cover"
    photo = _photo(client, world, fake, "leo", "cover")
    small = _photo(client, world, fake, "leo", "cover")
    cover = {"kind": "photo", "file_id": photo["id"], "small_file_id": small["id"]}
    saved = client.put(url, json=cover, headers=world.auth("leo"))
    assert saved.status_code == 200, saved.text
    assert saved.json()["cover"]["small_file_id"] == small["id"]
    # Everyone in the group gets it with the group.
    mine = client.get(f"{API}/me/spaces", headers=world.auth("maya")).json()
    juniper = next(s for s in mine if s["id"] == str(world.juniper.id))
    assert juniper["cover"]["small_file_id"] == small["id"]
    # Saving the same cover again changes nothing.
    page = client.get(f"{API}/spaces/{world.juniper.id}/page", headers=world.auth("leo")).json()
    assert client.put(url, json=cover, headers=world.auth("leo")).status_code == 200
    again = client.get(f"{API}/spaces/{world.juniper.id}/page", headers=world.auth("leo")).json()
    assert again["version"] == page["version"]
    # A new photo with no small square: the old photo and square both go.
    newer = _photo(client, world, fake, "leo", "cover")
    newer_cover = {"kind": "photo", "file_id": newer["id"]}
    assert client.put(url, json=newer_cover, headers=world.auth("leo")).status_code == 200
    assert db.get(StoredFile, photo["id"]) is None
    assert db.get(StoredFile, small["id"]) is None
    # The small square has to be a cover upload of this group's too.
    setup(client, world)
    lease = upload(client, world, fake, "maya")
    bad = {"kind": "photo", "file_id": newer["id"], "small_file_id": lease["id"]}
    assert client.put(url, json=bad, headers=world.auth("leo")).status_code == 400


# ─── Event covers ────────────────────────────────────────────────────────────


def test_an_event_keeps_its_cover(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    photo = _photo(client, world, fake, "maya", "event-covers")
    small = _photo(client, world, fake, "maya", "event-covers")
    cover = {
        "kind": "photo",
        "file_id": photo["id"],
        "small_file_id": small["id"],
        "width": 1600,
        "height": 900,
        "x": 30,
        "y": 60,
        "zoom": 1.5,
    }
    made = _new_event(client, world, "maya", cover=cover)
    assert made.status_code == 201, made.text
    event = made.json()
    assert event["cover"] == cover
    # Anyone in the group sees it, in the event and in lists.
    seen = client.get(f"{API}/events/{event['id']}", headers=world.auth("leo")).json()
    assert seen["cover"]["file_id"] == photo["id"]
    # Framing it again is a change like any other.
    reframed = _change(client, world, "maya", event, cover={**cover, "x": 70})
    assert reframed.status_code == 200, reframed.text
    assert reframed.json()["cover"]["x"] == 70
    assert reframed.json()["version"] == event["version"] + 1
    # Sending it with an old version is the usual "this changed".
    assert _change(client, world, "leo", event, cover={"kind": "none"}).status_code == 409
    # Taking it off deletes both pictures.
    gone = _change(client, world, "maya", reframed.json(), cover={"kind": "none"})
    assert gone.json()["cover"]["kind"] == "none"
    assert db.get(StoredFile, photo["id"]) is None
    assert db.get(StoredFile, small["id"]) is None


def test_event_covers_without_one_and_bad_ones(
    client: TestClient, world: World, fake: FakeStorage
) -> None:
    plain = _new_event(client, world, "maya").json()
    assert plain["cover"]["kind"] == "none"
    # Not a file that isn't there, and not a file from a Files module.
    missing = {"kind": "photo", "file_id": str(uuid.uuid4())}
    assert _new_event(client, world, "maya", cover=missing).status_code == 400
    setup(client, world)
    lease = upload(client, world, fake, "maya")
    not_a_cover = {"kind": "photo", "file_id": lease["id"]}
    assert _change(client, world, "maya", plain, cover=not_a_cover).status_code == 400
    # Not another group's picture.
    other = _photo(client, world, fake, "grace", "event-covers", space=world.aid)
    theirs = {"kind": "photo", "file_id": other["id"]}
    assert _change(client, world, "maya", plain, cover=theirs).status_code == 400


def test_who_may_upload_an_event_cover(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    url = f"{API}/spaces/{world.juniper.id}/event-covers/uploads"
    picture = {"name": "a.jpg", "size": MB, "type": "image/jpeg"}
    pdf = {"name": "a.pdf", "size": 10, "type": "application/pdf"}
    assert client.post(url, json=pdf, headers=world.auth("maya")).status_code == 400
    assert client.post(url, json=picture, headers=world.auth("olive")).status_code == 404
    world.juniper.permissions = {"createEvents": "admin"}
    db.commit()
    assert client.post(url, json=picture, headers=world.auth("maya")).status_code == 201
    world.juniper.permissions = {"createEvents": "owner"}
    db.commit()
    assert client.post(url, json=picture, headers=world.auth("maya")).status_code == 403


def test_people_invited_from_outside_see_the_cover(
    client: TestClient, world: World, fake: FakeStorage
) -> None:
    """Olive isn't in Juniper, but she's invited to Leo's party, so she can
    open its cover. Grace isn't invited, so she can't."""
    photo = _photo(client, world, fake, "leo", "event-covers")
    party = client.get(f"{API}/events/{world.party.id}", headers=world.auth("leo")).json()
    invitees = [p["id"] for p in party["invitees"]] + [str(world.people["olive"].id)]
    changed = _change(
        client,
        world,
        "leo",
        party,
        cover={"kind": "photo", "file_id": photo["id"]},
        invitees=invitees,
    )
    assert changed.status_code == 200, changed.text
    link = f"{API}/files/{photo['id']}/link"
    assert client.get(link, headers=world.auth("olive")).status_code == 200
    assert client.get(link, headers=world.auth("grace")).status_code == 404
    opened = client.get(
        f"{API}/files/{photo['id']}/open", headers=world.auth("olive"), follow_redirects=False
    )
    assert opened.status_code == 302


def test_the_worker_keeps_covers_in_use(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    used = _photo(client, world, fake, "maya", "event-covers")
    small = _photo(client, world, fake, "maya", "event-covers")
    unused = _photo(client, world, fake, "maya", "event-covers")
    group_small = _photo(client, world, fake, "leo", "cover")
    group_photo = _photo(client, world, fake, "leo", "cover")
    cover = {"kind": "photo", "file_id": used["id"], "small_file_id": small["id"]}
    assert _new_event(client, world, "maya", cover=cover).status_code == 201
    group_cover = {
        "kind": "photo",
        "file_id": group_photo["id"],
        "small_file_id": group_small["id"],
    }
    saved = client.put(
        f"{API}/spaces/{world.juniper.id}/cover", json=group_cover, headers=world.auth("leo")
    )
    assert saved.status_code == 200
    two_days_ago = datetime.now(UTC) - timedelta(days=2)
    db.execute(update(StoredFile).values(created_at=two_days_ago))
    db.commit()
    assert tidy.tidy(db) == 1
    assert db.get(StoredFile, unused["id"]) is None
    for kept in (used, small, group_photo, group_small):
        assert db.get(StoredFile, kept["id"]) is not None
