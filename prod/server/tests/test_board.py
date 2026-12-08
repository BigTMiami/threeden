"""A group's Board (Cycle 13): posts, comments, likes, pins, seen, who may,
and who hears about what.

The same world as test_events.py: Leo owns 14 Juniper Lane (private), where
Maya is an admin; Grace runs Eastside Mutual Aid (public), where Leo is a
plain member. Olive is in neither.
"""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.board.models import BoardPost
from app.live import changes
from app.notifications.models import Notification
from app.spaces.models import Membership
from tests.event_world import World

API = "/api/v1"
BOARD = "mod-board"


def add_module(
    client: TestClient, world: World, who: str, space, module_id: str, kind: str
) -> None:
    """Put a Board (or Forum) on the group's page."""
    found = client.get(f"{API}/spaces/{space.id}/page", headers=world.auth(who)).json()
    keys = ("id", "type", "title", "span", "rows", "tab", "list_id")
    modules = [{k: m[k] for k in keys} for m in found["modules"]]
    modules.append({"id": module_id, "type": kind, "title": kind})
    body = {
        "version": found["version"],
        "tabs": found["tabs"],
        "cover": found["cover"],
        "modules": modules,
    }
    response = client.put(f"{API}/spaces/{space.id}/page", json=body, headers=world.auth(who))
    assert response.status_code == 200, response.text


def post(client: TestClient, world: World, who: str, space, **fields):
    return client.post(
        f"{API}/spaces/{space.id}/boards/{BOARD}/posts",
        json={"body": "Rent is due Friday", **fields},
        headers=world.auth(who),
    )


def board(client: TestClient, world: World, who: str, space) -> dict:
    response = client.get(f"{API}/spaces/{space.id}/boards/{BOARD}", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def names(db: Session, kind: str) -> set[str]:
    """Who got this kind of notification, by first name."""
    db.expire_all()
    rows = db.execute(
        select(Account.name)
        .join(Notification, Notification.account_id == Account.id)
        .where(Notification.kind == kind)
    )
    return {name.split()[0] for (name,) in rows}


def setup(client: TestClient, world: World) -> None:
    add_module(client, world, "maya", world.juniper, BOARD, "announcements")


# ─── Posts ───────────────────────────────────────────────────────────────────


def test_posting_and_reading(client: TestClient, world: World, db: Session) -> None:
    setup(client, world)
    made = post(client, world, "maya", world.juniper, title="Rent")
    assert made.status_code == 201, made.text
    found = board(client, world, "leo", world.juniper)
    [shown] = found["posts"]
    assert (shown["title"], shown["body"]) == ("Rent", "Rent is due Friday")
    assert shown["author"]["id"] == str(world.people["maya"].id)
    assert shown["seen"] is False and found["unread"] == 1
    assert board(client, world, "maya", world.juniper)["posts"][0]["seen"] is True  # her own
    # Leo hears about it, in the bell.
    assert names(db, "board_post") == {"Leo"}
    # Sending it again (same id) doesn't make a second.
    again = post(client, world, "maya", world.juniper, id=made.json()["id"], title="Rent")
    assert (
        again.status_code == 201 and len(board(client, world, "leo", world.juniper)["posts"]) == 1
    )


def test_outsiders_and_missing_boards(client: TestClient, world: World) -> None:
    setup(client, world)
    olive = client.get(
        f"{API}/spaces/{world.juniper.id}/boards/{BOARD}", headers=world.auth("olive")
    )
    assert olive.status_code == 404
    none = client.get(f"{API}/spaces/{world.juniper.id}/boards/mod-nope", headers=world.auth("leo"))
    assert none.status_code == 404
    assert post(client, world, "maya", world.juniper, body="").status_code == 400  # no words


def test_who_may_post(client: TestClient, world: World, db: Session) -> None:
    add_module(client, world, "grace", world.aid, BOARD, "announcements")
    assert post(client, world, "leo", world.aid).status_code == 201  # members post, by default
    world.aid.permissions = {"postAnnouncements": "admin"}
    db.commit()
    assert post(client, world, "leo", world.aid).status_code == 403
    assert board(client, world, "leo", world.aid)["allowed"] == {
        "post": False,
        "pin": False,
        "moderate": False,
    }


def test_editing_and_deleting(client: TestClient, world: World) -> None:
    setup(client, world)
    made = post(client, world, "leo", world.juniper).json()
    url = f"{API}/board-posts/{made['id']}"
    mayas = client.patch(url, json={"body": "Mine now"}, headers=world.auth("maya"))
    assert mayas.status_code == 403  # only its author edits
    edited = client.patch(url, json={"body": "Rent is due Monday"}, headers=world.auth("leo"))
    assert edited.json()["body"] == "Rent is due Monday" and edited.json()["edited_at"]
    # Maya (an admin, so a moderator) may delete it.
    assert client.delete(url, headers=world.auth("maya")).status_code == 204
    assert board(client, world, "leo", world.juniper)["posts"] == []
    assert client.patch(url, json={"body": "x"}, headers=world.auth("leo")).status_code == 404


def test_pins_end(client: TestClient, world: World, db: Session) -> None:
    setup(client, world)
    old = post(client, world, "maya", world.juniper, body="Old news").json()
    new = post(client, world, "maya", world.juniper, body="New news").json()
    pinned = client.put(
        f"{API}/board-posts/{old['id']}/pin", json={"pin": "1w"}, headers=world.auth("maya")
    ).json()
    assert pinned["pinned"] is True
    assert pinned["pin_until"] is not None
    assert [p["body"] for p in board(client, world, "leo", world.juniper)["posts"]] == [
        "Old news",
        "New news",
    ]  # pinned first
    leo = client.put(
        f"{API}/board-posts/{new['id']}/pin", json={"pin": "forever"}, headers=world.auth("leo")
    )
    assert leo.status_code == 200  # Leo owns the group
    # A pin past its end isn't pinned any more.
    row = db.get(BoardPost, old["id"])
    assert row is not None
    row.pin_until = datetime.now(UTC) - timedelta(minutes=1)
    db.commit()
    shown = {p["body"]: p["pinned"] for p in board(client, world, "leo", world.juniper)["posts"]}
    assert shown == {"Old news": False, "New news": True}


def test_likes_and_seen(client: TestClient, world: World) -> None:
    setup(client, world)
    made = post(client, world, "maya", world.juniper).json()
    url = f"{API}/board-posts/{made['id']}"
    liked = client.put(f"{url}/like", json={"like": True}, headers=world.auth("leo")).json()
    assert liked["liked_by"] == [str(world.people["leo"].id)]
    client.put(f"{url}/like", json={"like": True}, headers=world.auth("leo"))  # twice: still one
    assert len(board(client, world, "maya", world.juniper)["posts"][0]["liked_by"]) == 1
    seen = client.put(f"{url}/seen", json={"seen": True}, headers=world.auth("leo")).json()
    assert seen["seen"] is True
    assert board(client, world, "leo", world.juniper)["unread"] == 0
    unseen = client.put(f"{url}/seen", json={"seen": False}, headers=world.auth("leo")).json()
    assert unseen["seen"] is False


# ─── Comments ────────────────────────────────────────────────────────────────


def test_comments_and_who_hears(client: TestClient, world: World, db: Session) -> None:
    add_module(client, world, "grace", world.aid, BOARD, "announcements")
    made = post(client, world, "grace", world.aid).json()
    url = f"{API}/board-posts/{made['id']}/comments"
    first = client.post(url, json={"body": "I’ll pay Thursday"}, headers=world.auth("leo"))
    assert first.status_code == 201, first.text
    assert names(db, "board_comment") == {"Grace"}  # the post's author
    client.post(url, json={"body": "Thanks!"}, headers=world.auth("grace"))
    assert names(db, "board_also_commented") == {"Leo"}  # he commented before
    comments = board(client, world, "leo", world.aid)["posts"][0]["comments"]
    assert [c["body"] for c in comments] == ["I’ll pay Thursday", "Thanks!"]
    # Only its author edits; its author or a moderator deletes.
    mine = comments[0]["id"]
    edit = client.patch(
        f"{API}/board-comments/{mine}", json={"body": "Friday"}, headers=world.auth("grace")
    )
    assert edit.status_code == 403
    gone = client.delete(f"{API}/board-comments/{mine}", headers=world.auth("grace"))
    assert gone.status_code == 200 and len(gone.json()["comments"]) == 1


def test_mentions_and_muting(client: TestClient, world: World, db: Session) -> None:
    setup(client, world)
    leo = db.get(Membership, (world.juniper.id, world.people["leo"].id))
    assert leo is not None
    leo.muted = True
    db.commit()
    post(client, world, "maya", world.juniper, body="Quiet hours, everyone")
    assert names(db, "board_post") == set()  # Leo muted the group
    leo_name = world.people["leo"].username
    post(client, world, "maya", world.juniper, body=f"@{leo_name} can you fix the porch?")
    assert names(db, "mentioned") == {"Leo"}  # a mention comes anyway
    assert names(db, "board_post") == set()


def test_live_board_messages(client: TestClient, world: World, db: Session) -> None:
    setup(client, world)
    made = post(client, world, "maya", world.juniper).json()
    space = str(world.juniper.id)
    [(people, message)] = changes.messages(db, {("boardpost", made["id"])})
    assert message == {"t": "board", "space": space, "module": BOARD}
    assert len(people) == 2
