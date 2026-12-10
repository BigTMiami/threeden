"""A group's Files (Cycle 15): uploads, folders, links, limits, who may, the
cover picture, and the worker's clean-up.

The same world as test_events.py: Leo owns 14 Juniper Lane, where Maya is
an admin; Grace runs Eastside Mutual Aid, where Leo is a plain member.
Olive is in neither. Storage is a FakeStorage: "uploading" a file is
putting its size in `fake.objects`.
"""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.files import routes as files_routes
from app.files import tidy
from app.files.models import Folder, StorageDeletion, StoredFile
from app.files.storage import FakeStorage, disposition, get_storage, key_for
from app.live import changes
from app.main import app
from app.pages.models import PageModule
from tests.event_world import World
from tests.test_board import add_module

API = "/api/v1"
FILES = "mod-files"
MB = 1024 * 1024


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeStorage]:
    storage = FakeStorage()
    app.dependency_overrides[get_storage] = lambda: storage
    monkeypatch.setattr(tidy, "get_storage", lambda: storage)
    yield storage
    app.dependency_overrides.pop(get_storage, None)


def setup(client: TestClient, world: World, space=None, who: str = "maya") -> None:
    add_module(client, world, who, space or world.juniper, FILES, "vault")


def start(client: TestClient, world: World, who: str, space=None, **fields):
    space = space or world.juniper
    return client.post(
        f"{API}/spaces/{space.id}/files/{FILES}/uploads",
        json={"name": "lease.pdf", "size": 2 * MB, "type": "application/pdf", **fields},
        headers=world.auth(who),
    )


def upload(
    client: TestClient, world: World, fake: FakeStorage, who: str, space=None, **fields
) -> dict:
    """Start an upload, "send" the file, and finish it."""
    started = start(client, world, who, space, **fields)
    assert started.status_code == 201, started.text
    made = started.json()["file"]
    fake.objects[_key(made)] = made["size"]
    done = client.post(f"{API}/files/{made['id']}/done", headers=world.auth(who))
    assert done.status_code == 200, done.text
    return done.json()


def _key(file: dict) -> str:
    return key_for(file["space_id"], file["id"])


def listing(client: TestClient, world: World, who: str, space=None) -> dict:
    space = space or world.juniper
    response = client.get(f"{API}/spaces/{space.id}/files/{FILES}", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def folder(
    client: TestClient, world: World, who: str, name: str, parent: str | None = None, space=None
):
    space = space or world.juniper
    return client.post(
        f"{API}/spaces/{space.id}/files/{FILES}/folders",
        json={"name": name, "parent_id": parent},
        headers=world.auth(who),
    )


# ─── Uploading and opening ───────────────────────────────────────────────────


def test_uploading_and_opening(client: TestClient, world: World, fake: FakeStorage) -> None:
    setup(client, world)
    started = start(client, world, "maya")
    assert started.status_code == 201, started.text
    body = started.json()
    made = body["file"]
    assert made["status"] == "uploading" and body["url"] and body["fields"]
    # Nobody sees it until it's done, and "done" before it arrives is refused.
    assert listing(client, world, "leo")["files"] == []
    early = client.post(f"{API}/files/{made['id']}/done", headers=world.auth("maya"))
    assert early.status_code == 400 and "didn’t arrive" in early.json()["detail"]
    fake.objects[_key(made)] = made["size"]
    done = client.post(f"{API}/files/{made['id']}/done", headers=world.auth("maya"))
    assert done.json()["status"] == "ready"
    found = listing(client, world, "leo")
    assert [f["name"] for f in found["files"]] == ["lease.pdf"]
    assert found["used"] == 2 * MB and found["ready"] is True
    # Leo opens it: a link (the app), or sent on to one (the website).
    link = client.get(f"{API}/files/{made['id']}/link", headers=world.auth("leo"))
    assert link.status_code == 200 and "lease.pdf" in link.json()["url"]
    opened = client.get(
        f"{API}/files/{made['id']}/open", headers=world.auth("leo"), follow_redirects=False
    )
    assert opened.status_code == 302 and opened.headers["location"].startswith(
        "https://storage.test/"
    )
    # Olive, outside the group, can't even tell it's there.
    assert (
        client.get(f"{API}/files/{made['id']}/link", headers=world.auth("olive")).status_code == 404
    )
    olive = client.get(
        f"{API}/spaces/{world.juniper.id}/files/{FILES}", headers=world.auth("olive")
    )
    assert olive.status_code == 404


def test_sending_twice_and_wrong_sizes(client: TestClient, world: World, fake: FakeStorage) -> None:
    setup(client, world)
    first = start(client, world, "maya").json()["file"]
    again = start(client, world, "maya", id=first["id"])
    assert again.status_code == 201 and again.json()["file"]["id"] == first["id"]
    assert start(client, world, "leo", id=first["id"]).status_code == 409  # not his
    fake.objects[_key(first)] = 999  # not what was promised
    wrong = client.post(f"{API}/files/{first['id']}/done", headers=world.auth("maya"))
    assert wrong.status_code == 400 and "size" in wrong.json()["detail"]


def test_limits(
    client: TestClient, world: World, fake: FakeStorage, monkeypatch: pytest.MonkeyPatch
) -> None:
    setup(client, world)
    big = start(client, world, "maya", size=31 * MB)
    assert big.status_code == 400
    assert big.json()["detail"] == "This file is 31 MB. Files can be up to 25 MB."
    monkeypatch.setattr(files_routes, "MAX_GROUP_BYTES", 3 * MB)
    upload(client, world, fake, "maya")  # 2 MB of 3
    full = start(client, world, "maya", name="photo.jpg", size=2 * MB)
    assert full.status_code == 400
    assert (
        full.json()["detail"]
        == "14 Juniper Lane has 1.0 MB of space left, and this file is 2.0 MB."
    )


def test_downloads_that_could_run_code_are_saved_instead() -> None:
    assert disposition("porch.jpg", "image/jpeg") == (
        "inline; filename*=UTF-8''porch.jpg",
        "image/jpeg",
    )
    assert disposition("page.html", "text/html") == (
        "attachment; filename*=UTF-8''page.html",
        "application/octet-stream",
    )
    assert disposition("logo.svg", "image/svg+xml")[0].startswith("attachment")


def test_not_set_up(client: TestClient, world: World) -> None:
    app.dependency_overrides[get_storage] = lambda: None
    try:
        setup(client, world)
        assert listing(client, world, "leo")["ready"] is False
        assert start(client, world, "maya").status_code == 503
    finally:
        app.dependency_overrides.pop(get_storage, None)


# ─── Folders, renaming and moving ────────────────────────────────────────────


def test_folders(client: TestClient, world: World, fake: FakeStorage) -> None:
    setup(client, world)
    house = folder(client, world, "maya", "House").json()
    porch = folder(client, world, "maya", "Porch", parent=house["id"]).json()
    lease = upload(client, world, fake, "maya", folder_id=house["id"])
    found = listing(client, world, "leo")
    assert {f["name"]: f["parent_id"] for f in found["folders"]} == {
        "House": None,
        "Porch": house["id"],
    }
    assert found["files"][0]["folder_id"] == house["id"]
    # A folder can't go inside itself, or inside a folder inside it.
    for target in (house["id"], porch["id"]):
        moved = client.patch(
            f"{API}/folders/{house['id']}", json={"parent_id": target}, headers=world.auth("maya")
        )
        assert moved.status_code == 400
    # Rename and move: anyone who may add (Leo, here).
    renamed = client.patch(
        f"{API}/files/{lease['id']}",
        json={"name": " Lease 2027.pdf ", "folder_id": None},
        headers=world.auth("leo"),
    )
    assert renamed.json()["name"] == "Lease 2027.pdf" and renamed.json()["folder_id"] is None
    top = client.patch(
        f"{API}/folders/{porch['id']}", json={"parent_id": None}, headers=world.auth("leo")
    )
    assert top.json()["parent_id"] is None
    # The app's way: PUT …/move, where no `to` is the top level.
    into = client.put(
        f"{API}/files/{lease['id']}/move", json={"to": house["id"]}, headers=world.auth("leo")
    )
    assert into.status_code == 200, into.text
    assert into.json()["folder_id"] == house["id"]
    out = client.put(f"{API}/files/{lease['id']}/move", json={}, headers=world.auth("leo"))
    assert out.json()["folder_id"] is None
    under = client.put(
        f"{API}/folders/{porch['id']}/move", json={"to": house["id"]}, headers=world.auth("leo")
    )
    assert under.json()["parent_id"] == house["id"]


def test_deleting_a_folder_deletes_whats_inside(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    setup(client, world)
    house = folder(client, world, "maya", "House").json()
    inner = folder(client, world, "maya", "Inner", parent=house["id"]).json()
    photo = upload(
        client, world, fake, "maya", name="porch.jpg", type="image/jpeg", folder_id=inner["id"]
    )
    deleted = client.delete(f"{API}/folders/{house['id']}", headers=world.auth("maya"))
    assert deleted.status_code == 204
    found = listing(client, world, "leo")
    assert found["folders"] == [] and found["files"] == [] and found["used"] == 0
    # Its stored copy is queued, and the worker deletes it.
    assert db.scalars(select(StorageDeletion.key)).all() == [_key(photo)]
    assert tidy.delete_stored(db) == 1
    assert fake.deleted == [_key(photo)] and db.scalars(select(StorageDeletion)).all() == []


# ─── Who may ─────────────────────────────────────────────────────────────────


def test_who_may(client: TestClient, world: World, fake: FakeStorage, db: Session) -> None:
    setup(client, world, world.aid, who="grace")
    graces = upload(client, world, fake, "grace", world.aid)
    leos = upload(client, world, fake, "leo", world.aid, name="flyer.pdf")
    # Leo (a member) can't delete Grace's file; Grace (the owner) can delete his.
    url = f"{API}/files/{graces['id']}"
    assert client.delete(url, headers=world.auth("leo")).status_code == 403
    assert (
        client.delete(f"{API}/files/{leos['id']}", headers=world.auth("grace")).status_code == 204
    )
    # Leo's folder with Grace's file in it: only a moderator deletes it.
    his = folder(client, world, "leo", "Flyers", space=world.aid).json()
    client.patch(url, json={"folder_id": his["id"]}, headers=world.auth("grace"))
    shown = next(
        f for f in listing(client, world, "leo", world.aid)["folders"] if f["id"] == his["id"]
    )
    assert shown["allowed"] == {"edit": True, "delete": False}
    assert client.delete(f"{API}/folders/{his['id']}", headers=world.auth("leo")).status_code == 403
    # Adding can be for admins only.
    world.aid.permissions = {"createInVault": "admin"}
    db.commit()
    assert start(client, world, "leo", world.aid).status_code == 403
    assert folder(client, world, "leo", "Mine", space=world.aid).status_code == 403
    assert listing(client, world, "leo", world.aid)["allowed"] == {"add": False, "moderate": False}


# ─── The cover picture ───────────────────────────────────────────────────────


def _save_cover(client: TestClient, world: World, cover: dict):
    page = client.get(f"{API}/spaces/{world.juniper.id}/page", headers=world.auth("leo")).json()
    keys = ("id", "type", "title", "span", "rows", "tab", "list_id")
    body = {
        "version": page["version"],
        "tabs": page["tabs"],
        "cover": cover,
        "modules": [{k: m[k] for k in keys} for m in page["modules"]],
    }
    return client.put(f"{API}/spaces/{world.juniper.id}/page", json=body, headers=world.auth("leo"))


def test_the_cover_picture(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    url = f"{API}/spaces/{world.juniper.id}/cover/uploads"
    pdf = client.post(
        url,
        json={"name": "a.pdf", "size": 10, "type": "application/pdf"},
        headers=world.auth("leo"),
    )
    assert pdf.status_code == 400  # a picture only
    made = client.post(
        url, json={"name": "porch.jpg", "size": MB, "type": "image/jpeg"}, headers=world.auth("leo")
    )
    photo = made.json()["file"]
    assert photo["module_id"] is None
    fake.objects[_key(photo)] = MB
    client.post(f"{API}/files/{photo['id']}/done", headers=world.auth("leo"))
    saved = _save_cover(client, world, {"kind": "photo", "file_id": photo["id"], "height": "tall"})
    assert saved.status_code == 200, saved.text
    assert saved.json()["cover"]["file_id"] == photo["id"]
    # A file from a Files module isn't a cover.
    setup(client, world)
    lease = upload(client, world, fake, "maya")
    assert _save_cover(client, world, {"kind": "photo", "file_id": lease["id"]}).status_code == 400
    # Replacing the photo deletes it.
    assert _save_cover(client, world, {"kind": "preset", "preset": "meadow"}).status_code == 200
    assert db.get(StoredFile, photo["id"]) is None
    assert _key(photo) in db.scalars(select(StorageDeletion.key)).all()


# ─── Clean-up and live updates ───────────────────────────────────────────────


def test_the_worker_lets_go_of_unused_files(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    setup(client, world)
    kept = upload(client, world, fake, "maya")
    stuck = start(client, world, "maya", name="never.pdf").json()["file"]
    day_ago = datetime.now(UTC) - timedelta(days=2)
    db.execute(update(StoredFile).values(created_at=day_ago))
    db.commit()
    assert tidy.tidy(db) == 1  # the unfinished upload
    assert db.get(StoredFile, stuck["id"]) is None and db.get(StoredFile, kept["id"]) is not None
    # Removed from the page: kept for a week (putting it back brings it back), then gone.
    house = folder(client, world, "maya", "House").json()
    db.execute(
        update(PageModule)
        .where(PageModule.id == FILES)
        .values(deleted_at=datetime.now(UTC) - timedelta(days=3))
    )
    db.commit()
    assert tidy.tidy(db) == 0
    db.execute(
        update(PageModule)
        .where(PageModule.id == FILES)
        .values(deleted_at=datetime.now(UTC) - timedelta(days=8))
    )
    db.commit()
    assert tidy.tidy(db) == 2
    assert db.get(Folder, house["id"]) is None and db.get(StoredFile, kept["id"]) is None


def test_deleting_the_group_deletes_its_files(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    setup(client, world)
    lease = upload(client, world, fake, "maya")
    assert (
        client.delete(f"{API}/spaces/{world.juniper.id}", headers=world.auth("leo")).status_code
        == 204
    )
    assert db.scalars(select(StorageDeletion.key)).all() == [_key(lease)]


def test_live_messages(client: TestClient, world: World, fake: FakeStorage) -> None:
    setup(client, world)
    lease = upload(client, world, fake, "maya")
    stored = StoredFile(id=lease["id"], space_id=world.juniper.id, module_id=FILES)
    assert changes._keys(stored) == [("files", str(world.juniper.id), FILES)]
    cover = StoredFile(space_id=world.juniper.id, module_id=None)
    assert changes._keys(cover) == []


def test_saving_just_the_cover(
    client: TestClient, world: World, fake: FakeStorage, db: Session
) -> None:
    """PUT /spaces/{id}/cover (Cycle 17): for the phone, and for a cover
    chosen while making a group. The group's cover then comes with it."""
    url = f"{API}/spaces/{world.juniper.id}/cover"
    made = client.post(
        f"{API}/spaces/{world.juniper.id}/cover/uploads",
        json={"name": "porch.jpg", "size": MB, "type": "image/jpeg"},
        headers=world.auth("maya"),
    )
    photo = made.json()["file"]
    fake.objects[_key(photo)] = MB
    client.post(f"{API}/files/{photo['id']}/done", headers=world.auth("maya"))
    saved = client.put(
        url, json={"kind": "photo", "file_id": photo["id"]}, headers=world.auth("maya")
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["cover"]["file_id"] == photo["id"]
    assert saved.json()["allowed"]["customize_appearance"] is True
    mine = client.get(f"{API}/me/spaces", headers=world.auth("leo")).json()
    juniper = next(s for s in mine if s["id"] == str(world.juniper.id))
    assert juniper["cover"] == {
        "kind": "photo",
        "preset": "",
        "file_id": photo["id"],
        "small_file_id": None,
        "height": "short",
    }
    # The page has it too, one version on.
    page = client.get(f"{API}/spaces/{world.juniper.id}/page", headers=world.auth("leo")).json()
    assert (page["cover"]["file_id"], page["version"]) == (photo["id"], 2)
    # A ready-made design replaces it, and the photo goes.
    preset = {"kind": "preset", "preset": "harbor", "height": "tall"}
    assert client.put(url, json=preset, headers=world.auth("leo")).status_code == 200
    assert db.get(StoredFile, photo["id"]) is None
    # Not someone else's file; not without the permission; not outsiders.
    assert (
        client.put(
            url, json={"kind": "photo", "file_id": str(uuid.uuid4())}, headers=world.auth("leo")
        ).status_code
        == 400
    )
    world.juniper.permissions = {"customizeAppearance": "owner"}
    db.commit()
    assert client.put(url, json={"kind": "none"}, headers=world.auth("maya")).status_code == 403
    assert client.put(url, json={"kind": "none"}, headers=world.auth("olive")).status_code == 404
    spaces = client.get(f"{API}/me/spaces", headers=world.auth("maya")).json()
    assert (
        next(s for s in spaces if s["id"] == str(world.juniper.id))["allowed"][
            "customize_appearance"
        ]
        is False
    )
