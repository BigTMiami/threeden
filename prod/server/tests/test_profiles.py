"""Your profile and photo (Cycle 19).

The same world as test_events.py: Leo owns 14 Juniper Lane, where Maya is
an admin; Grace runs Eastside Mutual Aid, where Leo is a member. Olive is
in neither. Storage is a FakeStorage, as in test_files.py.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.accounts.models import AccountPhoto
from app.files import tidy
from app.files.models import StorageDeletion
from app.files.storage import FakeStorage, get_storage, photo_key_for
from app.main import app
from tests.event_world import World

API = "/api/v1"
SIZE = 20_000


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeStorage]:
    storage = FakeStorage()
    app.dependency_overrides[get_storage] = lambda: storage
    monkeypatch.setattr(tidy, "get_storage", lambda: storage)
    yield storage
    app.dependency_overrides.pop(get_storage, None)


def _photo(client: TestClient, world: World, fake: FakeStorage, who: str) -> str:
    """Upload a photo (not yet saved as `who`'s). Returns its id."""
    made = client.post(
        f"{API}/me/photo/uploads",
        json={"size": SIZE, "type": "image/jpeg"},
        headers=world.auth(who),
    )
    assert made.status_code == 201, made.text
    photo_id = made.json()["photo_id"]
    fake.objects[photo_key_for(world.people[who].id, photo_id)] = SIZE
    done = client.post(f"{API}/me/photo/{photo_id}/done", headers=world.auth(who))
    assert done.status_code == 204, done.text
    return photo_id


def test_changing_your_profile(client: TestClient, world: World) -> None:
    changed = client.patch(
        f"{API}/me",
        json={
            "name": "  Leo   Lopez ",
            "username": "@Leo.L",
            "bio": " Bikes everywhere. ",
            "color": "#7b3fa0",
        },
        headers=world.auth("leo"),
    )
    assert changed.status_code == 200, changed.text
    me = changed.json()
    assert (me["name"], me["username"], me["bio"], me["color"]) == (
        "Leo Lopez",
        "leo.l",
        "Bikes everywhere.",
        "#7B3FA0",
    )
    # Only what's sent changes; color null lets the apps pick again.
    again = client.patch(f"{API}/me", json={"color": None}, headers=world.auth("leo")).json()
    assert (again["name"], again["bio"], again["color"]) == ("Leo Lopez", "Bikes everywhere.", None)
    # Others see the new name and username.
    members = client.get(f"{API}/spaces/{world.juniper.id}/members", headers=world.auth("maya"))
    leo = next(
        m["account"] for m in members.json() if m["account"]["id"] == str(world.people["leo"].id)
    )
    assert (leo["name"], leo["username"]) == ("Leo Lopez", "leo.l")


def test_what_isnt_allowed(client: TestClient, world: World) -> None:
    def problem(body: dict) -> tuple[int, str]:
        r = client.patch(f"{API}/me", json=body, headers=world.auth("leo"))
        return r.status_code, r.json().get("detail", "")

    assert problem({"username": "maya"}) == (409, "@maya is taken.")
    assert problem({"username": "x"})[0] == 400
    assert problem({"name": "   "}) == (400, "Add your name.")
    assert problem({"bio": "a" * 301})[0] == 400
    assert problem({"color": "blue"})[0] == 422
    # Keeping your own username is fine.
    assert problem({"username": "leo"})[0] == 200


def test_photos(client: TestClient, world: World, fake: FakeStorage, db: Session) -> None:
    first = _photo(client, world, fake, "leo")
    saved = client.patch(f"{API}/me", json={"photo_id": first}, headers=world.auth("leo"))
    assert saved.status_code == 200 and saved.json()["photo_id"] == first

    # Anyone signed in sees it: Olive shares no group with Leo.
    found = client.get(f"{API}/accounts/leo", headers=world.auth("olive")).json()
    assert found["photo_id"] == first
    link = client.get(f"{API}/photos/{first}/link", headers=world.auth("olive"))
    assert link.status_code == 200 and "photos/" in link.json()["url"]
    opened = client.get(
        f"{API}/photos/{first}/open", headers=world.auth("olive"), follow_redirects=False
    )
    assert opened.status_code == 302
    # Not for people who aren't signed in.
    assert client.get(f"{API}/photos/{first}/link").status_code == 401

    # A new photo replaces it, and the old one is deleted (and leaves storage).
    second = _photo(client, world, fake, "leo")
    client.patch(f"{API}/me", json={"photo_id": second}, headers=world.auth("leo"))
    assert db.get(AccountPhoto, first) is None
    assert (
        photo_key_for(world.people["leo"].id, first)
        in db.scalars(select(StorageDeletion.key)).all()
    )
    # Removing it.
    gone = client.patch(f"{API}/me", json={"photo_id": None}, headers=world.auth("leo")).json()
    assert gone["photo_id"] is None and db.get(AccountPhoto, second) is None


def test_photo_uploads_that_go_wrong(client: TestClient, world: World, fake: FakeStorage) -> None:
    def start(body: dict, who: str = "leo"):
        return client.post(f"{API}/me/photo/uploads", json=body, headers=world.auth(who))

    assert start({"size": SIZE, "type": "text/html"}).status_code == 400
    assert start({"size": 3 * 1024 * 1024, "type": "image/jpeg"}).status_code == 400
    made = start({"size": SIZE, "type": "image/png"}).json()
    photo_id = made["photo_id"]
    # Not arrived yet; then the wrong size.
    assert (
        client.post(f"{API}/me/photo/{photo_id}/done", headers=world.auth("leo")).status_code == 400
    )
    fake.objects[photo_key_for(world.people["leo"].id, photo_id)] = SIZE + 1
    assert (
        client.post(f"{API}/me/photo/{photo_id}/done", headers=world.auth("leo")).status_code == 400
    )
    # Not finished: it can't be saved, or seen.
    saved = client.patch(f"{API}/me", json={"photo_id": photo_id}, headers=world.auth("leo"))
    assert saved.status_code == 400
    assert (
        client.get(f"{API}/photos/{photo_id}/link", headers=world.auth("maya")).status_code == 404
    )
    # Someone else's photo can't be finished or saved as yours.
    maya_photo = _photo(client, world, fake, "maya")
    assert (
        client.post(f"{API}/me/photo/{maya_photo}/done", headers=world.auth("leo")).status_code
        == 404
    )
    assert (
        client.patch(
            f"{API}/me", json={"photo_id": maya_photo}, headers=world.auth("leo")
        ).status_code
        == 400
    )


def test_not_set_up(client: TestClient, world: World) -> None:
    app.dependency_overrides[get_storage] = lambda: None
    try:
        made = client.post(
            f"{API}/me/photo/uploads",
            json={"size": SIZE, "type": "image/jpeg"},
            headers=world.auth("leo"),
        )
        assert made.status_code == 503
    finally:
        app.dependency_overrides.pop(get_storage, None)


def test_tidy_lets_go_of_unused_photos(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    kept = _photo(client, world, fake, "leo")
    client.patch(f"{API}/me", json={"photo_id": kept}, headers=world.auth("leo"))
    never_saved = _photo(client, world, fake, "leo")
    db.execute(update(AccountPhoto).values(created_at=datetime.now(UTC) - timedelta(days=2)))
    db.commit()
    tidy.tidy(db)
    assert db.get(AccountPhoto, kept) is not None
    assert db.get(AccountPhoto, never_saved) is None
    tidy.delete_stored(db)
    assert photo_key_for(world.people["leo"].id, never_saved) in fake.deleted
