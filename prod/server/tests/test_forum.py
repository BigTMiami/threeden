"""A group's Forum (Cycle 13): threads, nested replies, following, "new"
counts, pins and locks, settings, who may, and who hears about what.

The same world as test_events.py: Leo owns 14 Juniper Lane (private), where
Maya is an admin; Grace runs Eastside Mutual Aid (public), where Leo is a
plain member. Olive is in neither.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.live import changes
from tests.event_world import World
from tests.test_board import add_module, names

API = "/api/v1"
FORUM = "mod-forum"


def start(client: TestClient, world: World, who: str, space, **fields):
    return client.post(
        f"{API}/spaces/{space.id}/forums/{FORUM}/threads",
        json={"title": "Paint colors?", "body": "For the porch", "tag": "Ideas", **fields},
        headers=world.auth(who),
    )


def reply(client: TestClient, world: World, who: str, thread_id: str, **fields):
    return client.post(
        f"{API}/forum-threads/{thread_id}/replies",
        json={"body": "Blue", **fields},
        headers=world.auth(who),
    )


def forum(client: TestClient, world: World, who: str, space) -> dict:
    response = client.get(f"{API}/spaces/{space.id}/forums/{FORUM}", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def setup(client: TestClient, world: World) -> None:
    add_module(client, world, "maya", world.juniper, FORUM, "forum")


def test_a_thread_and_its_replies(client: TestClient, world: World, db: Session) -> None:
    setup(client, world)
    made = start(client, world, "leo", world.juniper)
    assert made.status_code == 201, made.text
    thread = made.json()
    assert thread["following"] is True  # the author follows it
    assert names(db, "forum_thread") == set()  # new threads stay quiet, by default
    first = reply(client, world, "maya", thread["id"]).json()
    assert names(db, "forum_reply") == {"Leo"}  # he follows it
    top = first["replies"][0]["id"]
    nested = reply(client, world, "leo", thread["id"], body="Or green", parent_id=top).json()
    assert [(r["body"], r["parent_id"]) for r in nested["replies"]] == [
        ("Blue", None),
        ("Or green", top),
    ]
    assert names(db, "forum_reply") == {"Leo", "Maya"}  # Maya follows it since replying
    # Settings and the defaults.
    found = forum(client, world, "maya", world.juniper)
    assert found["settings"]["tags"] == ["General", "Questions", "Ideas", "Meetings"]
    assert found["allowed"] == {"start": True, "moderate": True, "pin": True}


def test_new_replies_and_seen(client: TestClient, world: World) -> None:
    setup(client, world)
    thread = start(client, world, "leo", world.juniper).json()
    reply(client, world, "maya", thread["id"])
    reply(client, world, "maya", thread["id"], body="Or red")
    assert forum(client, world, "leo", world.juniper)["threads"][0]["new_replies"] == 2
    seen = client.put(f"{API}/forum-threads/{thread['id']}/seen", headers=world.auth("leo"))
    assert seen.json()["new_replies"] == 0


def test_following(client: TestClient, world: World, db: Session) -> None:
    setup(client, world)
    thread = start(client, world, "leo", world.juniper).json()
    off = client.put(
        f"{API}/forum-threads/{thread['id']}/follow",
        json={"follow": False},
        headers=world.auth("leo"),
    )
    assert off.json()["following"] is False
    reply(client, world, "maya", thread["id"])
    assert names(db, "forum_reply") == set()  # Leo stopped following


def test_deleting_a_reply_others_answered(client: TestClient, world: World) -> None:
    setup(client, world)
    thread = start(client, world, "leo", world.juniper).json()
    top = reply(client, world, "maya", thread["id"]).json()["replies"][0]["id"]
    answer = reply(client, world, "leo", thread["id"], body="Why?", parent_id=top).json()
    leos = answer["replies"][1]["id"]
    # Maya's has an answer: it stays as "[deleted]".
    kept = client.delete(f"{API}/forum-replies/{top}", headers=world.auth("maya")).json()
    assert [(r["deleted"], r["body"], r["author"]) for r in kept["replies"][:1]] == [
        (True, "", None)
    ]
    # Leo's has none: it goes.
    gone = client.delete(f"{API}/forum-replies/{leos}", headers=world.auth("leo")).json()
    assert len(gone["replies"]) == 1


def test_pin_lock_and_settings(client: TestClient, world: World, db: Session) -> None:
    add_module(client, world, "grace", world.aid, FORUM, "forum")
    thread = start(client, world, "leo", world.aid).json()
    url = f"{API}/forum-threads/{thread['id']}"
    # Leo, a plain member, can't pin or lock; Grace can.
    assert client.patch(url, json={"pinned": True}, headers=world.auth("leo")).status_code == 403
    locked = client.patch(url, json={"locked": True, "pinned": True}, headers=world.auth("grace"))
    assert locked.json()["locked"] is True and locked.json()["pinned"] is True
    assert reply(client, world, "grace", thread["id"]).status_code == 403  # locked
    # Only admins start threads, from now on.
    settings = {
        "who_can_start": "admins",
        "notify_new_threads": True,
        "tags": ["News", " News ", ""],
    }
    changed = client.put(
        f"{API}/spaces/{world.aid.id}/forums/{FORUM}/settings",
        json=settings,
        headers=world.auth("grace"),
    )
    assert changed.status_code == 200 and changed.json()["settings"]["tags"] == ["News"]
    refused = client.put(
        f"{API}/spaces/{world.aid.id}/forums/{FORUM}/settings",
        json=settings,
        headers=world.auth("leo"),
    )
    assert refused.status_code == 403
    assert start(client, world, "leo", world.aid).status_code == 403
    assert start(client, world, "grace", world.aid, title="Pantry hours").status_code == 201
    assert names(db, "forum_thread") == {"Leo"}  # the Forum tells everyone now


def test_editing_threads(client: TestClient, world: World) -> None:
    setup(client, world)
    thread = start(client, world, "leo", world.juniper).json()
    url = f"{API}/forum-threads/{thread['id']}"
    assert client.patch(url, json={"title": "Mine"}, headers=world.auth("maya")).status_code == 403
    edited = client.patch(url, json={"title": "Porch paint?"}, headers=world.auth("leo")).json()
    assert edited["title"] == "Porch paint?" and edited["edited_at"]
    assert client.delete(url, headers=world.auth("maya")).status_code == 204  # a moderator
    assert forum(client, world, "leo", world.juniper)["threads"] == []
    olive = client.get(
        f"{API}/spaces/{world.juniper.id}/forums/{FORUM}", headers=world.auth("olive")
    )
    assert olive.status_code == 404


def test_live_forum_messages(client: TestClient, world: World, db: Session) -> None:
    setup(client, world)
    thread = start(client, world, "leo", world.juniper).json()
    [(_, message)] = changes.messages(db, {("forumthread", thread["id"])})
    assert message == {"t": "forum", "space": str(world.juniper.id), "module": FORUM}
