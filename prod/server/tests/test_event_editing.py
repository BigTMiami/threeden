"""Making, changing, and deleting events; co-hosts, invitations, the waitlist,
and two people editing at once (Cycle 7). The same world as test_events.py:
Leo owns 14 Juniper Lane, where Maya is an admin; Grace runs Eastside Mutual
Aid (public), where Leo is a member; Olive is in neither."""

from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from tests.event_world import SOON, World, rsvp, titles

NEW = {
    "title": "Game night",
    "starts_at": (SOON + timedelta(days=1)).isoformat(),
    "ends_at": (SOON + timedelta(days=1, hours=3)).isoformat(),
    "time_zone": "America/New_York",
}


def create(client: TestClient, world: World, who: str, space, **fields):
    return client.post(
        f"/api/v1/spaces/{space.id}/events", json={**NEW, **fields}, headers=world.auth(who)
    )


def patch(client: TestClient, world: World, who: str, event_id, **fields):
    return client.patch(f"/api/v1/events/{event_id}", json=fields, headers=world.auth(who))


def read(client: TestClient, world: World, who: str, event_id):
    return client.get(f"/api/v1/events/{event_id}", headers=world.auth(who))


# ─── Making one ──────────────────────────────────────────────────────────────


def test_a_member_makes_an_event_and_hosts_it(client: TestClient, world: World) -> None:
    response = create(client, world, "leo", world.aid, location="  The hall ")
    assert response.status_code == 201, response.text
    event = response.json()
    assert event["host"]["username"] == "leo"
    assert event["updated_by"]["username"] == "leo"
    assert event["location"] == "The hall"
    assert event["version"] == 1
    assert event["allowed"] == {"edit": True, "delete": True}
    assert event["counts"] == {"going": 0, "maybe": 0, "no": 0, "waitlist": 0}
    seen = client.get(
        f"/api/v1/spaces/{world.aid.id}/events", headers=world.auth("grace")
    )  # the group sees it
    assert "Game night" in titles(seen)


def test_only_members_make_events(client: TestClient, world: World) -> None:
    assert create(client, world, "olive", world.juniper).status_code == 404  # private
    response = create(client, world, "olive", world.aid)  # public, but not hers
    assert response.status_code == 403
    assert client.post(f"/api/v1/spaces/{world.aid.id}/events", json=NEW).status_code == 401


def test_a_group_can_keep_events_to_admins(client: TestClient, world: World, db: Session) -> None:
    world.aid.permissions = {"createEvents": "admin"}
    db.commit()
    assert create(client, world, "leo", world.aid).status_code == 403
    space = client.get(f"/api/v1/spaces/{world.aid.id}", headers=world.auth("leo")).json()
    assert space["allowed"]["create_events"] is False
    assert create(client, world, "grace", world.aid).status_code == 201


def test_what_a_new_event_must_have(client: TestClient, world: World) -> None:
    early = (SOON - timedelta(days=1)).isoformat()
    assert create(client, world, "leo", world.aid, ends_at=early).status_code == 400
    assert create(client, world, "leo", world.aid, title="   ").status_code == 422
    assert create(client, world, "leo", world.aid, time_zone="Mars/Olympus").status_code == 422
    assert create(client, world, "leo", world.aid, starts_at="2026-12-05T19:00").status_code == 422
    assert create(client, world, "leo", world.aid, capacity=0).status_code == 422


def test_all_day_items_run_midnight_to_midnight(client: TestClient, world: World) -> None:
    event = create(
        client,
        world,
        "leo",
        world.aid,
        all_day=True,
        starts_at="2026-12-05T15:00:00-05:00",
        ends_at="2026-12-06T09:00:00-05:00",
    ).json()
    assert event["starts_at"] == "2026-12-05T05:00:00Z"
    assert event["ends_at"] == "2026-12-07T05:00:00Z"  # through the 6th


def test_an_entry_is_for_the_whole_group(client: TestClient, world: World) -> None:
    entry = create(
        client, world, "leo", world.aid, kind="entry", visibility="invite", capacity=5
    ).json()
    assert (entry["visibility"], entry["capacity"]) == ("group", None)


# ─── Who may change one ──────────────────────────────────────────────────────


def test_any_member_edits_what_the_whole_group_sees(client: TestClient, world: World) -> None:
    volunteers = read(client, world, "leo", world.volunteers.id).json()  # Grace's, group
    assert volunteers["allowed"]["edit"] is True
    response = patch(client, world, "leo", world.volunteers.id, version=1, title="Volunteers!")
    assert response.status_code == 200, response.text
    event = response.json()
    assert (event["title"], event["version"]) == ("Volunteers!", 2)
    assert event["updated_by"]["username"] == "leo"
    assert event["host"]["username"] == "grace"


def test_invite_only_and_public_events_are_their_hosts(client: TestClient, world: World) -> None:
    pantry = read(client, world, "leo", world.pantry.id).json()  # Grace's, public
    assert pantry["allowed"] == {"edit": False, "delete": False}
    assert patch(client, world, "leo", world.pantry.id, version=1, title="x").status_code == 403
    assert (
        client.delete(f"/api/v1/events/{world.pantry.id}", headers=world.auth("leo")).status_code
        == 403
    )
    assert patch(client, world, "olive", world.pantry.id, version=1, title="x").status_code == 403


def test_admins_edit_everything(client: TestClient, world: World) -> None:
    # Leo's invite-only party; Maya is an admin (`moderate`).
    response = patch(client, world, "maya", world.party.id, version=1, location="The roof")
    assert response.status_code == 200, response.text


def test_a_group_can_keep_group_events_to_admins(
    client: TestClient, world: World, db: Session
) -> None:
    world.aid.permissions = {"createEvents": "admin"}
    db.commit()
    assert read(client, world, "leo", world.volunteers.id).json()["allowed"]["edit"] is False


def test_cohosts_edit_too(client: TestClient, world: World) -> None:
    leo = str(world.people["leo"].id)
    response = patch(client, world, "grace", world.pantry.id, version=1, cohosts=[leo])
    assert response.status_code == 200, response.text
    assert [p["username"] for p in response.json()["cohosts"]] == ["leo"]
    assert (
        patch(client, world, "leo", world.pantry.id, version=2, title="Pantry").status_code == 200
    )


def test_cohosts_are_in_the_group(client: TestClient, world: World) -> None:
    olive = str(world.people["olive"].id)
    assert (
        patch(client, world, "grace", world.pantry.id, version=1, cohosts=[olive]).status_code
        == 400
    )


def test_inviting_someone_lets_them_see_it(client: TestClient, world: World) -> None:
    assert read(client, world, "olive", world.party.id).status_code == 404
    invitees = [str(world.people[p].id) for p in ("maya", "olive")]
    response = patch(client, world, "leo", world.party.id, version=1, invitees=invitees)
    assert response.status_code == 200, response.text
    assert read(client, world, "olive", world.party.id).status_code == 200


def test_saving_nothing_new_keeps_the_version(client: TestClient, world: World) -> None:
    event = patch(client, world, "maya", world.meeting.id, version=1, title="House meeting").json()
    assert event["version"] == 1


def test_required_fields_cant_be_emptied(client: TestClient, world: World) -> None:
    assert patch(client, world, "maya", world.meeting.id, version=1, title=None).status_code == 400
    assert (
        patch(client, world, "maya", world.meeting.id, version=1, ends_at=None).status_code == 200
    )


# ─── Editing at the same time ────────────────────────────────────────────────


def test_a_stale_version_gets_the_event_as_it_is_now(client: TestClient, world: World) -> None:
    assert (
        patch(client, world, "maya", world.meeting.id, version=1, title="Meeting").status_code
        == 200
    )
    response = patch(client, world, "leo", world.meeting.id, version=1, location="Kitchen")
    assert response.status_code == 409
    body = response.json()
    assert "changed" in body["detail"]
    assert body["event"]["title"] == "Meeting"
    assert body["event"]["version"] == 2
    assert body["event"]["updated_by"]["username"] == "maya"
    # Sent again on top of hers, both changes stick.
    again = patch(client, world, "leo", world.meeting.id, version=2, location="Kitchen").json()
    assert (again["title"], again["location"]) == ("Meeting", "Kitchen")


def test_deleted_meanwhile(client: TestClient, world: World) -> None:
    assert (
        client.delete(f"/api/v1/events/{world.meeting.id}", headers=world.auth("maya")).status_code
        == 204
    )
    response = patch(client, world, "leo", world.meeting.id, version=1, title="Meeting")
    assert response.status_code == 409
    body = response.json()
    assert "deleted" in body["detail"]
    assert body["event"]["deleted_at"] is not None
    assert body["event"]["updated_by"]["username"] == "maya"


# ─── Deleting and Undo ───────────────────────────────────────────────────────


def test_delete_and_undo(client: TestClient, world: World) -> None:
    url = f"/api/v1/events/{world.meeting.id}"
    assert client.delete(url, headers=world.auth("maya")).status_code == 204
    assert read(client, world, "leo", world.meeting.id).status_code == 404
    listed = client.get(f"/api/v1/spaces/{world.juniper.id}/events", headers=world.auth("leo"))
    assert "House meeting" not in titles(listed)
    restored = client.post(f"{url}/restore", headers=world.auth("maya"))
    assert restored.status_code == 200, restored.text
    assert restored.json()["deleted_at"] is None
    assert restored.json()["version"] == 3
    assert read(client, world, "leo", world.meeting.id).status_code == 200


def test_a_deleted_event_is_gone_for_those_who_cant_edit_it(
    client: TestClient, world: World
) -> None:
    assert (
        client.delete(f"/api/v1/events/{world.pantry.id}", headers=world.auth("grace")).status_code
        == 204
    )
    url = f"/api/v1/events/{world.pantry.id}/restore"
    assert client.post(url, headers=world.auth("leo")).status_code == 404
    assert client.post(url, headers=world.auth("grace")).status_code == 200


# ─── The waitlist ────────────────────────────────────────────────────────────


def test_the_waitlist_moves_up_when_a_spot_opens(
    client: TestClient, world: World, db: Session
) -> None:
    # Coat sorting: room for 2, Grace is going.
    assert rsvp(client, world, "leo", world.sorting, "going").status_code == 200
    assert rsvp(client, world, "olive", world.sorting, "going").status_code == 409  # full
    olive = rsvp(client, world, "olive", world.sorting, "waitlist").json()
    assert olive["my_answer"] == "waitlist"
    maya = rsvp(client, world, "maya", world.sorting, "waitlist").json()
    assert [p["username"] for p in maya["waitlist"]] == ["olive", "maya"]
    assert maya["counts"]["waitlist"] == 2

    # Leo can't go after all: Olive, first in line, moves up.
    event = rsvp(client, world, "leo", world.sorting, "no").json()
    assert {r["account"]["username"]: r["answer"] for r in event["rsvps"]} == {
        "grace": "going",
        "leo": "no",
        "olive": "going",
        "maya": "waitlist",
    }

    # Grace makes room for more: Maya too.
    grown = patch(client, world, "grace", world.sorting.id, version=1, capacity=4).json()
    assert grown["counts"] == {"going": 3, "maybe": 0, "no": 1, "waitlist": 0}


def test_the_waitlist_with_room_is_going(client: TestClient, world: World) -> None:
    event = rsvp(client, world, "leo", world.sorting, "waitlist").json()
    assert event["my_answer"] == "going"


def test_lowering_the_capacity_moves_nobody(client: TestClient, world: World) -> None:
    rsvp(client, world, "leo", world.sorting, "going")
    event = patch(client, world, "grace", world.sorting.id, version=1, capacity=1).json()
    assert event["counts"]["going"] == 2


# ─── Finding someone to invite ───────────────────────────────────────────────


def test_finding_someone_by_username(client: TestClient, world: World) -> None:
    found = client.get("/api/v1/accounts/@Olive", headers=world.auth("leo"))
    assert found.status_code == 200
    assert found.json() == {
        "id": str(world.people["olive"].id),
        "name": "Olive",
        "username": "olive",
        "photo_id": None,
        "color": None,
    }
    assert client.get("/api/v1/accounts/nobody", headers=world.auth("leo")).status_code == 404
    assert client.get("/api/v1/accounts/olive").status_code == 401


def test_the_app_can_name_a_new_event(client: TestClient, world: World) -> None:
    event_id = "01937a4c-0000-7000-8000-000000000001"
    first = create(client, world, "leo", world.aid, id=event_id)
    assert first.status_code == 201
    assert first.json()["id"] == event_id
    again = create(client, world, "leo", world.aid, id=event_id)  # a retry: the same event
    assert again.json()["id"] == event_id
    listed = client.get(f"/api/v1/spaces/{world.aid.id}/events", headers=world.auth("leo"))
    assert titles(listed).count("Game night") == 1
    assert create(client, world, "grace", world.aid, id=event_id).status_code == 409


def test_clearing_a_limit_without_null(client: TestClient, world: World) -> None:
    event = patch(client, world, "grace", world.sorting.id, version=1, clear=["capacity"]).json()
    assert event["capacity"] is None
