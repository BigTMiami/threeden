"""Messages (Cycle 14): direct, small and group conversations, sending,
reading, editing, deleting, reactions, quotes, earlier pages, blocking,
pushes and live messages.

The same world as test_events.py: Leo owns 14 Juniper Lane (private), where
Maya is an admin; Grace runs Eastside Mutual Aid (public), where Leo is a
plain member. Olive is in neither. So Leo shares a group with Maya and with
Grace, but Maya and Grace share none.
"""

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.live import changes
from app.notifications import push
from app.notifications.models import Job, Notification
from app.spaces.models import Membership
from tests.event_world import World
from tests.test_board import add_module
from tests.test_notifications import add_phone, unread

API = "/api/v1"
CHAT = "mod-chat"


def start(client: TestClient, world: World, who: str, *others: str, **fields):
    people = [str(world.people[o].id) for o in others]
    return client.post(
        f"{API}/conversations", json={"people": people, **fields}, headers=world.auth(who)
    )


def direct(client: TestClient, world: World, who: str, other: str) -> str:
    response = start(client, world, who, other)
    assert response.status_code == 200, response.text
    return response.json()["id"]


def send(client: TestClient, world: World, who: str, conversation: str, body: str, **fields):
    return client.post(
        f"{API}/conversations/{conversation}/messages",
        json={"body": body, **fields},
        headers=world.auth(who),
    )


def sent(client: TestClient, world: World, who: str, conversation: str, body: str) -> dict:
    response = send(client, world, who, conversation, body)
    assert response.status_code == 201, response.text
    return response.json()


def opened(client: TestClient, world: World, who: str, conversation: str) -> dict:
    response = client.get(f"{API}/conversations/{conversation}", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def listing(client: TestClient, world: World, who: str) -> dict:
    response = client.get(f"{API}/conversations", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def pushes(db: Session, world: World, who: str) -> list[str]:
    """The message pushes waiting for this person: their words."""
    db.expire_all()
    rows = db.scalars(
        select(Notification)
        .join(Job)
        .where(Notification.account_id == world.people[who].id, Notification.kind == "message")
        .order_by(Notification.created_at)
    )
    return [n.text for n in rows]


# ─── Starting ────────────────────────────────────────────────────────────────


def test_a_direct_conversation_is_found_not_made_twice(client: TestClient, world: World) -> None:
    first = direct(client, world, "leo", "maya")
    assert direct(client, world, "leo", "maya") == first
    assert direct(client, world, "maya", "leo") == first  # from either side
    found = opened(client, world, "maya", first)
    assert found["kind"] == "direct"
    assert [p["username"] for p in found["people"]] == ["leo", "maya"]
    assert found["allowed"] == {"send": True, "rename": False, "leave": False}


def test_only_people_you_share_a_group_with(client: TestClient, world: World) -> None:
    assert start(client, world, "olive", "leo").status_code == 403
    assert start(client, world, "maya", "grace").status_code == 403  # no group in common
    assert start(client, world, "leo", "maya", "olive").status_code == 403
    # Strangers can't see a conversation they're not in.
    conversation = direct(client, world, "leo", "maya")
    response = client.get(f"{API}/conversations/{conversation}", headers=world.auth("grace"))
    assert response.status_code == 404


# ─── Sending, reading, and unread ────────────────────────────────────────────


def test_sending_and_reading(client: TestClient, world: World) -> None:
    conversation = direct(client, world, "maya", "leo")
    sent(client, world, "maya", conversation, "Are you coming tonight?")
    last = sent(client, world, "maya", conversation, "I'm bringing soup")
    leo = listing(client, world, "leo")
    assert leo["unread"] == 2
    [row] = leo["conversations"]
    assert row["unread"] == 2 and row["last_message"]["body"] == "I'm bringing soup"
    assert listing(client, world, "maya")["unread"] == 0  # her own messages
    read = client.put(
        f"{API}/conversations/{conversation}/read",
        json={"up_to": last["id"]},
        headers=world.auth("leo"),
    )
    assert read.json() == {"unread": 0, "total": 0}
    # Sending it again (same id) doesn't make a second.
    again = send(client, world, "maya", conversation, "I'm bringing soup", id=last["id"])
    assert again.status_code == 201
    assert len(opened(client, world, "leo", conversation)["messages"]) == 2


def test_editing_deleting_reactions_and_quotes(client: TestClient, world: World) -> None:
    conversation = direct(client, world, "maya", "leo")
    question = sent(client, world, "maya", conversation, "Soup or salad?")
    answer = send(client, world, "leo", conversation, "Soup!", reply_to_id=question["id"]).json()
    assert answer["reply_to"]["body"] == "Soup or salad?"

    url = f"{API}/messages/{question['id']}"
    leo, maya = world.auth("leo"), world.auth("maya")
    assert client.patch(url, json={"body": "Hi"}, headers=leo).status_code == 403  # not his
    edited = client.patch(url, json={"body": "Soup or bread?"}, headers=maya).json()
    assert edited["body"] == "Soup or bread?" and edited["edited_at"]

    reacted = client.put(f"{url}/reactions", json={"emoji": "👍", "on": True}, headers=leo).json()
    assert reacted["reactions"] == [{"emoji": "👍", "people": [str(world.people["leo"].id)]}]
    back = client.put(f"{url}/reactions", json={"emoji": "👍", "on": False}, headers=leo).json()
    assert back["reactions"] == []
    client.put(f"{url}/reactions", json={"emoji": "🎉", "on": True}, headers=leo)
    wrong = client.put(f"{url}/reactions", json={"emoji": "🐍", "on": True}, headers=leo)
    assert wrong.status_code == 422  # only the four

    assert client.delete(url, headers=leo).status_code == 403  # not his
    deleted = client.delete(url, headers=maya).json()
    assert deleted["deleted"] and deleted["body"] == "" and deleted["reactions"] == []
    found = opened(client, world, "leo", conversation)["messages"]
    assert found[1]["reply_to"] == {
        "id": question["id"],
        "author": found[0]["author"],
        "body": "",
        "deleted": True,
    }
    # A deleted message doesn't count as unread, and can't be edited.
    assert client.patch(url, json={"body": "x"}, headers=maya).status_code == 400


def test_earlier_messages_a_page_at_a_time(client: TestClient, world: World) -> None:
    conversation = direct(client, world, "maya", "leo")
    for n in range(55):
        sent(client, world, "maya", conversation, f"Message {n}")
    newest = opened(client, world, "leo", conversation)
    assert len(newest["messages"]) == 50 and newest["more"] is True
    assert newest["messages"][0]["body"] == "Message 5"
    assert newest["messages"][-1]["body"] == "Message 54"
    earlier = client.get(
        f"{API}/conversations/{conversation}/messages",
        params={"before": newest["messages"][0]["id"]},
        headers=world.auth("leo"),
    ).json()
    assert [m["body"] for m in earlier["messages"]] == [f"Message {n}" for n in range(5)]
    assert earlier["more"] is False


# ─── Small conversations ─────────────────────────────────────────────────────


def test_a_small_conversation_renamed_and_left(client: TestClient, world: World) -> None:
    made = start(client, world, "leo", "maya", "grace", name="Saturday ride")
    assert made.status_code == 200, made.text
    conversation = made.json()["id"]
    assert made.json()["kind"] == "small" and made.json()["name"] == "Saturday ride"
    renamed = client.patch(
        f"{API}/conversations/{conversation}",
        json={"name": "Sunday ride"},
        headers=world.auth("maya"),
    )
    assert renamed.json()["name"] == "Sunday ride"
    left = client.post(f"{API}/conversations/{conversation}/leave", headers=world.auth("grace"))
    assert left.status_code == 204
    assert opened(client, world, "leo", conversation)["people"] == [
        {
            "id": str(world.people[p].id),
            "name": p.title(),
            "username": p,
            "photo_id": None,
            "color": None,
        }
        for p in ("leo", "maya")
    ]
    gone = client.get(f"{API}/conversations/{conversation}", headers=world.auth("grace"))
    assert gone.status_code == 404
    # A direct conversation can't be renamed or left.
    one = direct(client, world, "leo", "maya")
    url = f"{API}/conversations/{one}"
    assert client.patch(url, json={"name": "x"}, headers=world.auth("leo")).status_code == 403
    assert client.post(f"{url}/leave", headers=world.auth("leo")).status_code == 403


# ─── A group's chat ──────────────────────────────────────────────────────────


def group_chat(client: TestClient, world: World, who: str, space) -> dict:
    response = client.get(f"{API}/spaces/{space.id}/chats/{CHAT}", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def test_a_groups_chat(client: TestClient, world: World, db: Session) -> None:
    add_module(client, world, "maya", world.juniper, CHAT, "chat")
    chat = group_chat(client, world, "leo", world.juniper)
    assert chat["kind"] == "group" and chat["space"]["name"] == "14 Juniper Lane"
    assert group_chat(client, world, "maya", world.juniper)["id"] == chat["id"]  # one chat
    olive = client.get(f"{API}/spaces/{world.juniper.id}/chats/{CHAT}", headers=world.auth("olive"))
    assert olive.status_code == 404
    nope = client.get(f"{API}/spaces/{world.juniper.id}/chats/mod-x", headers=world.auth("leo"))
    assert nope.status_code == 404

    hello = sent(client, world, "leo", chat["id"], "Who's around Saturday?")
    assert listing(client, world, "maya")["conversations"][0]["id"] == chat["id"]
    assert listing(client, world, "maya")["unread"] == 1
    # Maya is an admin, so she may delete Leo's message (moderate).
    assert (
        client.delete(f"{API}/messages/{hello['id']}", headers=world.auth("maya")).status_code
        == 200
    )

    # Someone who joins later sees the chat, and it isn't all unread from before.
    db.add(Membership(space_id=world.juniper.id, account_id=world.people["olive"].id))
    db.commit()
    assert group_chat(client, world, "olive", world.juniper)["unread"] == 0


def test_plain_members_dont_delete_others_messages(client: TestClient, world: World) -> None:
    add_module(client, world, "grace", world.aid, CHAT, "chat")
    chat = group_chat(client, world, "grace", world.aid)
    grace = sent(client, world, "grace", chat["id"], "Pantry at 10")
    response = client.delete(f"{API}/messages/{grace['id']}", headers=world.auth("leo"))
    assert response.status_code == 403


# ─── Blocking ────────────────────────────────────────────────────────────────


def test_blocking(client: TestClient, world: World) -> None:
    conversation = direct(client, world, "leo", "maya")
    sent(client, world, "leo", conversation, "Hi")
    leo_id = str(world.people["leo"].id)
    blocked = client.put(
        f"{API}/me/blocks/{leo_id}", json={"blocked": True}, headers=world.auth("maya")
    )
    assert [p["username"] for p in blocked.json()["people"]] == ["leo"]
    # Hidden from Maya; Leo still has it, but neither can send.
    assert listing(client, world, "maya")["conversations"] == []
    assert opened(client, world, "leo", conversation)["allowed"]["send"] is False
    assert send(client, world, "leo", conversation, "Hello?").status_code == 403
    assert send(client, world, "maya", conversation, "Hello?").status_code == 403
    assert start(client, world, "leo", "maya").status_code == 403
    assert opened(client, world, "maya", conversation)["blocked_by_me"] is True
    # Unblocking brings it back.
    client.put(f"{API}/me/blocks/{leo_id}", json={"blocked": False}, headers=world.auth("maya"))
    assert len(listing(client, world, "maya")["conversations"]) == 1
    assert client.get(f"{API}/me/blocks", headers=world.auth("maya")).json() == {"people": []}
    me = str(world.people["maya"].id)
    yourself = client.put(
        f"{API}/me/blocks/{me}", json={"blocked": True}, headers=world.auth("maya")
    )
    assert yourself.status_code == 400


# ─── Pushes ──────────────────────────────────────────────────────────────────


def test_a_direct_message_is_pushed_not_put_in_the_bell(
    client: TestClient, world: World, db: Session
) -> None:
    add_phone(client, world, "leo")
    conversation = direct(client, world, "maya", "leo")
    sent(client, world, "maya", conversation, "Are you coming tonight?")
    assert pushes(db, world, "leo") == ["Maya: Are you coming tonight?"]
    assert pushes(db, world, "maya") == []  # not to the sender (and she has no phone)
    assert unread(client, world, "leo") == 0  # not in the bell

    # What Apple gets: the conversation, and a badge that counts the message.
    note = db.scalar(select(Notification).where(Notification.kind == "message"))
    payload = push.payload(note, push.badge(db, world.people["leo"].id))  # type: ignore[arg-type]
    assert payload["conversation_id"] == conversation
    assert payload["aps"]["thread-id"] == conversation and payload["aps"]["badge"] == 1


def test_turning_message_pushes_off(client: TestClient, world: World, db: Session) -> None:
    add_phone(client, world, "leo")
    settings = client.patch(
        f"{API}/me/notification-settings", json={"messages": "off"}, headers=world.auth("leo")
    )
    assert settings.json() == {"email": "on", "push": "needs", "messages": "off"}
    sent(client, world, "maya", direct(client, world, "maya", "leo"), "Hi")
    assert pushes(db, world, "leo") == []


def test_a_groups_chat_pushes_only_mentions(client: TestClient, world: World, db: Session) -> None:
    add_phone(client, world, "leo")
    add_phone(client, world, "maya", token="cd" * 32)
    add_module(client, world, "maya", world.juniper, CHAT, "chat")
    chat = group_chat(client, world, "leo", world.juniper)["id"]
    sent(client, world, "maya", chat, "Anyone around?")
    assert pushes(db, world, "leo") == []  # unread counts only
    # Muting the group doesn't stop an @mention.
    db.execute(
        Membership.__table__.update()
        .where(Membership.account_id == world.people["leo"].id)
        .values(muted=True)
    )
    db.commit()
    sent(client, world, "maya", chat, "@leo can you get the door?")
    assert pushes(db, world, "leo") == [
        "Maya in 14 Juniper Lane’s chat: @leo can you get the door?"
    ]
    # Never from someone either of you blocked.
    maya_id = str(world.people["maya"].id)
    client.put(f"{API}/me/blocks/{maya_id}", json={"blocked": True}, headers=world.auth("leo"))
    sent(client, world, "maya", chat, "@leo hello?")
    assert len(pushes(db, world, "leo")) == 1


def test_a_small_conversation_pushes_everyone_else(
    client: TestClient, world: World, db: Session
) -> None:
    add_phone(client, world, "maya")
    add_phone(client, world, "grace", token="cd" * 32)
    conversation = start(client, world, "leo", "maya", "grace").json()["id"]
    sent(client, world, "leo", conversation, "Ride at 9?")
    assert pushes(db, world, "maya") == ["Leo (to you and 1 other): Ride at 9?"]
    assert pushes(db, world, "grace") == ["Leo (to you and 1 other): Ride at 9?"]


# ─── Live messages ───────────────────────────────────────────────────────────


def test_live_messages(client: TestClient, world: World, db: Session) -> None:
    conversation = direct(client, world, "maya", "leo")
    message = sent(client, world, "maya", conversation, "Hi")
    people = sorted(str(world.people[p].id) for p in ("leo", "maya"))
    expected = {"t": "chat", "conversation": conversation}
    assert changes.messages(db, {("chat", conversation)}) == [(people, expected)]
    assert changes.messages(db, {("chatmessage", message["id"])}) == [(people, expected)]
    # Reading it: only the reader hears (their other screens' counts).
    leo = str(world.people["leo"].id)
    assert changes.messages(db, {("chatread", conversation, leo)}) == [([leo], expected)]
    assert changes.messages(db, {("chats", leo)}) == [([leo], {"t": "chats"})]
    # A group's chat: everyone in the group.
    add_module(client, world, "maya", world.juniper, CHAT, "chat")
    chat = group_chat(client, world, "leo", world.juniper)["id"]
    [(members, _)] = changes.messages(db, {("chat", chat)})
    assert len(members) == 2


# ─── Group chats on Home (Cycle 16) ──────────────────────────────────────────


def on_home(client: TestClient, world: World, who: str, before: str | None = None) -> dict:
    query = f"?before={before}" if before else ""
    response = client.get(f"{API}/me/group-messages{query}", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def test_group_chats_together_on_home(client: TestClient, world: World) -> None:
    add_module(client, world, "maya", world.juniper, CHAT, "chat")
    add_module(client, world, "grace", world.aid, CHAT, "chat")
    juniper = group_chat(client, world, "maya", world.juniper)["id"]
    aid = group_chat(client, world, "grace", world.aid)["id"]
    hello = sent(client, world, "maya", juniper, "Who's around Saturday?")
    gone = sent(client, world, "maya", juniper, "Oops")
    client.delete(f"{API}/messages/{gone['id']}", headers=world.auth("maya"))
    sent(client, world, "grace", aid, "Pantry needs hands")
    sent(client, world, "leo", aid, "I can come")
    sent(client, world, "maya", direct(client, world, "maya", "leo"), "Just for you")

    # Leo is in both groups: their chats together, newest first, with each group.
    found = on_home(client, world, "leo")
    assert [(m["body"], m["space"]["name"], m["unread"]) for m in found["messages"]] == [
        ("I can come", "Eastside Mutual Aid", False),  # his own
        ("Pantry needs hands", "Eastside Mutual Aid", False),  # read when he wrote
        ("Who's around Saturday?", "14 Juniper Lane", True),
    ]
    assert found["more"] is False
    assert found["messages"][2]["module_id"] == CHAT
    # Maya sees only Juniper's; Olive, in neither group, sees nothing.
    assert [m["body"] for m in on_home(client, world, "maya")["messages"]] == [hello["body"]]
    assert on_home(client, world, "olive")["messages"] == []

    # Replying from Home quotes the message, and reads the chat.
    send(client, world, "leo", juniper, "Me!", reply_to_id=hello["id"])
    now = on_home(client, world, "leo")["messages"]
    reply, first = now[0], next(m for m in now if m["id"] == hello["id"])
    assert reply["reply_to"]["body"] == hello["body"] and reply["space"]["id"] == str(
        world.juniper.id
    )
    assert first["unread"] is False


def test_group_messages_a_page_at_a_time(client: TestClient, world: World) -> None:
    add_module(client, world, "maya", world.juniper, CHAT, "chat")
    chat = group_chat(client, world, "maya", world.juniper)["id"]
    for n in range(25):
        sent(client, world, "maya", chat, f"Message {n}")
    first = on_home(client, world, "leo")
    assert len(first["messages"]) == 20 and first["more"] is True
    assert first["messages"][0]["body"] == "Message 24"
    rest = on_home(client, world, "leo", before=first["messages"][-1]["id"])
    assert [m["body"] for m in rest["messages"]] == [f"Message {n}" for n in range(4, -1, -1)]
    assert rest["more"] is False
    # Olive can't page from a message she can't see.
    olive = client.get(
        f"{API}/me/group-messages?before={first['messages'][0]['id']}", headers=world.auth("olive")
    )
    assert olive.status_code == 404


def test_hiding_a_groups_chat_from_home(client: TestClient, world: World, db: Session) -> None:
    add_module(client, world, "maya", world.juniper, CHAT, "chat")
    add_module(client, world, "grace", world.aid, CHAT, "chat")
    juniper = group_chat(client, world, "maya", world.juniper)["id"]
    aid = group_chat(client, world, "grace", world.aid)["id"]
    sent(client, world, "maya", juniper, "From Juniper")
    sent(client, world, "grace", aid, "From the pantry")
    talk = direct(client, world, "maya", "leo")

    def hide(who: str, conversation: str, shown: bool = False):
        return client.put(
            f"{API}/conversations/{conversation}/home",
            json={"shown": shown},
            headers=world.auth(who),
        )

    hidden = hide("leo", aid)
    assert hidden.status_code == 200 and hidden.json()["on_home"] is False
    assert [m["body"] for m in on_home(client, world, "leo")["messages"]] == ["From Juniper"]
    shown = {c["id"]: c["on_home"] for c in listing(client, world, "leo")["conversations"]}
    assert shown == {juniper: True, aid: False, talk: False}
    # It's Leo's choice alone, and the chat is still unread in Messages.
    assert [m["body"] for m in on_home(client, world, "grace")["messages"]] == ["From the pantry"]
    assert listing(client, world, "leo")["unread"] == 2
    # Only a group's chat is on Home; only its members may choose.
    assert hide("leo", talk).status_code == 400
    assert hide("olive", juniper).status_code == 404
    # Leo's other screens hear about it (and no one else).
    leo = str(world.people["leo"].id)
    assert changes.messages(db, {("chatread", aid, leo)}) == [
        ([leo], {"t": "chat", "conversation": aid})
    ]

    assert hide("leo", aid, shown=True).json()["on_home"] is True
    assert len(on_home(client, world, "leo")["messages"]) == 2
