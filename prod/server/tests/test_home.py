"""Home: what needs you, and what's coming up (Cycle 7.5). The events world:
Leo owns 14 Juniper Lane, where Maya is an admin; Grace runs Eastside Mutual
Aid (public), where Leo is a member; Olive is in neither."""

from datetime import UTC, datetime, timedelta

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.events.models import Event, EventInvitee
from app.spaces.models import JoinRequest
from tests.event_world import SOON, World, rsvp


def home(client: TestClient, world: World, who: str, **params) -> dict:
    response = client.get("/api/v1/me/home", params=params, headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def titles(events: list[dict]) -> list[str]:
    return [e["title"] for e in events]


def test_signed_in_only(client: TestClient) -> None:
    assert client.get("/api/v1/me/home").status_code == 401


def test_events_in_your_groups_you_havent_answered(client: TestClient, world: World) -> None:
    mine = home(client, world, "leo")
    # Soonest first: not his own party, not the Rent due entry.
    assert titles(mine["to_answer"]) == [
        "House meeting",
        "Saturday free pantry",
        "Volunteer meeting",
        "Coat sorting party",
    ]
    assert mine["to_answer"][0]["allowed"] == {"edit": True, "delete": True}  # he owns Juniper
    assert titles(mine["coming_up"]) == ["Surprise party"]  # he hosts it


def test_invitations_come_first(client: TestClient, world: World) -> None:
    maya = home(client, world, "maya")
    assert titles(maya["to_answer"]) == ["Surprise party"]  # she's going to the meeting
    assert titles(maya["coming_up"]) == ["House meeting", "Surprise party"]  # going; invited


def test_answering_moves_it(client: TestClient, world: World) -> None:
    assert rsvp(client, world, "leo", world.meeting, "no").status_code == 200
    assert rsvp(client, world, "leo", world.pantry, "maybe").status_code == 200
    mine = home(client, world, "leo")
    assert titles(mine["to_answer"]) == ["Volunteer meeting", "Coat sorting party"]
    # Can't go drops off; Maybe is coming up.
    assert titles(mine["coming_up"]) == ["Saturday free pantry", "Surprise party"]


def test_cant_go_to_an_invitation_drops_it(client: TestClient, world: World) -> None:
    assert rsvp(client, world, "maya", world.party, "no").status_code == 200
    maya = home(client, world, "maya")
    assert maya["to_answer"] == []
    assert titles(maya["coming_up"]) == ["House meeting"]


def test_only_what_you_could_open(client: TestClient, world: World, db: Session) -> None:
    # Someone else's invite-only event in Leo's group, and a deleted one.
    secret = Event(
        space_id=world.aid.id,
        title="Board dinner",
        starts_at=SOON,
        ends_at=SOON + timedelta(hours=2),
        time_zone="America/New_York",
        visibility="invite",
        created_by=world.people["grace"].id,
    )
    db.add(secret)
    world.volunteers.deleted_at = datetime.now(UTC)
    db.commit()
    leo = home(client, world, "leo")
    assert "Board dinner" not in titles(leo["to_answer"] + leo["coming_up"])
    assert "Volunteer meeting" not in titles(leo["to_answer"] + leo["coming_up"])
    # Invited: now it needs him, first.
    db.add(EventInvitee(event_id=secret.id, account_id=world.people["leo"].id))
    db.commit()
    leo = home(client, world, "leo")
    assert titles(leo["to_answer"])[0] == "Board dinner"
    assert "Board dinner" in titles(leo["coming_up"])


def test_public_events_in_other_groups_dont_need_you(client: TestClient, world: World) -> None:
    olive = home(client, world, "olive")
    assert olive == {
        "to_answer": [],
        "join_requests": [],
        "my_requests": [],
        "coming_up": [],
        "my_tasks": [],
        "tasks_to_take": [],
    }


def test_past_and_far_off(client: TestClient, world: World, db: Session) -> None:
    world.pantry.starts_at = datetime.now(UTC) - timedelta(days=2)
    world.pantry.ends_at = world.pantry.starts_at + timedelta(hours=2)
    db.commit()
    soon = home(client, world, "leo", days=10)
    assert titles(soon["to_answer"]) == ["House meeting", "Volunteer meeting"]  # not 20 days off
    response = client.get("/api/v1/me/home", params={"days": 61}, headers=world.auth("leo"))
    assert response.status_code == 422


def test_in_progress_is_still_coming_up(client: TestClient, world: World, db: Session) -> None:
    world.party.starts_at = datetime.now(UTC) - timedelta(hours=1)
    world.party.ends_at = datetime.now(UTC) + timedelta(hours=1)
    db.commit()
    assert titles(home(client, world, "leo")["coming_up"]) == ["Surprise party"]
    # but it's too late to ask Maya
    assert home(client, world, "maya")["to_answer"] == []


def test_join_requests(client: TestClient, world: World, db: Session) -> None:
    db.add(JoinRequest(space_id=world.juniper.id, account_id=world.people["olive"].id))
    db.commit()
    for admin in ["leo", "maya"]:
        waiting = home(client, world, admin)["join_requests"]
        assert [(w["space"]["name"], w["count"]) for w in waiting] == [("14 Juniper Lane", 1)]
    assert home(client, world, "grace")["join_requests"] == []
    assert [s["name"] for s in home(client, world, "olive")["my_requests"]] == ["14 Juniper Lane"]
