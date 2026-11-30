"""The events tests' world, like the demo: Leo owns 14 Juniper Lane (private),
where Maya is an admin; Grace runs Eastside Mutual Aid (public), where Leo is
a member. Olive is in neither. The `world` fixture is shared through conftest.py.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.sessions import create_session
from app.events.models import Event, EventInvitee, EventRsvp
from app.spaces.models import Membership, Space

SOON = datetime.now(UTC).replace(microsecond=0) + timedelta(days=3)


@dataclass
class World:
    people: dict[str, Account]
    tokens: dict[str, str]
    juniper: Space
    aid: Space
    meeting: Event  # Juniper, group event, hosted by Maya
    rent: Event  # Juniper, a calendar entry
    party: Event  # Juniper, invite-only, hosted by Leo, Maya invited
    pantry: Event  # Aid, public
    volunteers: Event  # Aid, group only
    sorting: Event  # Aid, public, room for 2

    def auth(self, who: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.tokens[who]}"}


def _event(space: Space, title: str, **fields) -> Event:
    return Event(
        space_id=space.id,
        title=title,
        starts_at=fields.pop("starts_at", SOON),
        ends_at=fields.pop("ends_at", SOON + timedelta(hours=2)),
        time_zone="America/New_York",
        **fields,
    )


@pytest.fixture
def world(db: Session) -> World:
    people = {
        name: Account(
            username=name, email=f"{name}@example.com", name=name.title(), password_hash="x"
        )
        for name in ["leo", "maya", "grace", "olive"]
    }
    db.add_all(people.values())
    db.flush()
    juniper = Space(slug="juniper", name="14 Juniper Lane", visibility="private")
    aid = Space(slug="mutualaid", name="Eastside Mutual Aid", visibility="public")
    db.add_all([juniper, aid])
    db.flush()
    db.add_all(
        [
            Membership(space_id=juniper.id, account_id=people["leo"].id, role="owner"),
            Membership(space_id=juniper.id, account_id=people["maya"].id, role="admin"),
            Membership(space_id=aid.id, account_id=people["grace"].id, role="owner"),
            Membership(space_id=aid.id, account_id=people["leo"].id, role="member"),
        ]
    )
    meeting = _event(juniper, "House meeting", created_by=people["maya"].id)
    rent = _event(
        juniper,
        "Rent due",
        kind="entry",
        all_day=True,
        starts_at=SOON + timedelta(days=10),
        ends_at=SOON + timedelta(days=11),
    )
    party = _event(juniper, "Surprise party", visibility="invite", created_by=people["leo"].id)
    pantry = _event(aid, "Saturday free pantry", visibility="public", created_by=people["grace"].id)
    volunteers = _event(aid, "Volunteer meeting", created_by=people["grace"].id)
    sorting = _event(
        aid,
        "Coat sorting party",
        visibility="public",
        capacity=2,
        starts_at=SOON + timedelta(days=20),
        ends_at=SOON + timedelta(days=20, hours=2),
    )
    db.add_all([meeting, rent, party, pantry, volunteers, sorting])
    db.flush()
    db.add_all(
        [
            EventInvitee(event_id=party.id, account_id=people["maya"].id),
            EventRsvp(event_id=meeting.id, account_id=people["maya"].id, answer="going"),
            EventRsvp(event_id=sorting.id, account_id=people["grace"].id, answer="going"),
        ]
    )
    db.commit()
    tokens = {name: create_session(db, account, "ios", "test") for name, account in people.items()}
    db.commit()
    return World(people, tokens, juniper, aid, meeting, rent, party, pantry, volunteers, sorting)


def titles(response) -> list[str]:
    assert response.status_code == 200, response.text
    return [e["title"] for e in response.json()]


def rsvp(client: TestClient, world: World, who: str, event: Event, answer: str | None, **extra):
    return client.put(
        f"/api/v1/events/{event.id}/rsvp", json={"answer": answer, **extra}, headers=world.auth(who)
    )
