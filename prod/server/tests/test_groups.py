"""Your own groups (Cycle 6): making them, settings, invite links, joining,
asking to join, roles, removing, leaving, handing over, deleting, and the
audit log. Each rule has an allowed and a refused case.

The setup: Leo owns 14 Juniper Lane (private, invite only), where Maya is an
admin and Theo a member; Grace owns Eastside Mutual Aid (public, ask to
join), where Leo is a member. Olive is in neither.
"""

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.accounts.models import Account
from app.auth.sessions import create_session
from app.chat.models import Block
from app.core import ratelimit
from app.events.models import Event
from app.live import changes
from app.notifications.models import Notification
from app.spaces.access import new_invite
from app.spaces.models import AuditEntry, Invite, Membership, Space, SpaceInvitation

API = "/api/v1"


@dataclass
class World:
    people: dict[str, Account]
    tokens: dict[str, str]
    juniper: Space
    aid: Space
    db: Session

    def auth(self, who: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.tokens[who]}"}

    def id(self, who: str) -> str:
        return str(self.people[who].id)

    def actions(self, space: Space) -> list[str]:
        self.db.expire_all()
        rows = self.db.scalars(
            select(AuditEntry).where(AuditEntry.space_id == space.id).order_by(AuditEntry.id)
        )
        return [r.action for r in rows]

    def role(self, space: Space, who: str) -> str | None:
        self.db.expire_all()
        found = self.db.get(Membership, (space.id, self.people[who].id))
        return found.role if found else None


@pytest.fixture
def world(db: Session) -> World:
    people = {
        name: Account(
            username=name, email=f"{name}@example.com", name=name.title(), password_hash="x"
        )
        for name in ["leo", "maya", "theo", "grace", "olive"]
    }
    db.add_all(people.values())
    db.flush()
    juniper = Space(slug="juniper", name="14 Juniper Lane", visibility="private", joining="invite")
    aid = Space(
        slug="mutualaid", name="Eastside Mutual Aid", visibility="public", joining="request"
    )
    db.add_all([juniper, aid])
    db.flush()
    db.add_all(
        [
            Membership(space_id=juniper.id, account_id=people["leo"].id, role="owner"),
            Membership(space_id=juniper.id, account_id=people["maya"].id, role="admin"),
            Membership(space_id=juniper.id, account_id=people["theo"].id, role="member"),
            Membership(space_id=aid.id, account_id=people["grace"].id, role="owner"),
            Membership(space_id=aid.id, account_id=people["leo"].id, role="member"),
        ]
    )
    db.flush()
    new_invite(db, juniper, people["leo"].id)
    new_invite(db, aid, people["grace"].id)
    db.commit()
    tokens = {name: create_session(db, account, "ios", "test") for name, account in people.items()}
    db.commit()
    return World(people, tokens, juniper, aid, db)


def ok(response, code: int = 200):
    assert response.status_code == code, response.text
    return response.json() if response.content else None


def refused(response, code: int) -> str:
    assert response.status_code == code, response.text
    return response.json()["detail"]


def code_of(client: TestClient, world: World, space: Space, who: str = "leo") -> str:
    return ok(client.get(f"{API}/spaces/{space.id}/invite", headers=world.auth(who)))["invite"][
        "code"
    ]


# ─── Making a group ───────────────────────────────────────────────────────


def test_anyone_signed_in_makes_a_group_and_owns_it(client: TestClient, world: World) -> None:
    made = ok(
        client.post(
            f"{API}/spaces",
            json={"name": "  Book   club ", "description": "Monthly", "visibility": "private"},
            headers=world.auth("olive"),
        ),
        201,
    )
    assert (made["name"], made["role"], made["member_count"]) == ("Book club", "owner", 1)
    assert made["joining"] == "invite" and made["invite_expiry"] == "30d"
    assert made["allowed"] == {
        "edit_details": True,
        "manage_members": True,
        "manage_roles": True,
        "share_invite": True,
        "create_events": True,
        "edit_homepage": True,
        "customize_appearance": True,
        "delete": True,
    }
    # It comes with an invite link, which lasts 30 days.
    link = ok(client.get(f"{API}/spaces/{made['id']}/invite", headers=world.auth("olive")))[
        "invite"
    ]
    assert len(link["code"]) == 12 and link["created_by"]["username"] == "olive"
    expires = datetime.fromisoformat(link["expires_at"])
    assert timedelta(days=29) < expires - datetime.now(UTC) <= timedelta(days=30)
    names = [s["name"] for s in client.get(f"{API}/me/spaces", headers=world.auth("olive")).json()]
    assert names == ["Book club"]


def test_making_a_group_needs_a_name_and_an_account(client: TestClient, world: World) -> None:
    assert refused(
        client.post(f"{API}/spaces", json={"name": "   "}, headers=world.auth("olive")), 422
    )
    assert refused(client.post(f"{API}/spaces", json={"name": "Club"}), 401)


def test_reading_a_group(client: TestClient, world: World) -> None:
    mine = ok(client.get(f"{API}/spaces/{world.juniper.id}", headers=world.auth("theo")))
    assert mine["role"] == "member"
    assert mine["allowed"] == {
        "edit_details": False,
        "manage_members": False,
        "manage_roles": False,
        "share_invite": True,  # invite only: every member shares the link
        "create_events": True,
        "edit_homepage": False,  # a member: making task lists is for admins
        "customize_appearance": False,  # the cover is for admins too
        "delete": False,
    }
    # A public group, to someone not in it (even signed out); a private one is 404.
    public = ok(client.get(f"{API}/spaces/{world.aid.id}", headers=world.auth("olive")))
    assert public["role"] is None and public["joining"] == "request"
    assert ok(client.get(f"{API}/spaces/{world.aid.id}"))["name"] == "Eastside Mutual Aid"
    refused(client.get(f"{API}/spaces/{world.juniper.id}", headers=world.auth("olive")), 404)


# ─── Settings ─────────────────────────────────────────────────────────────


def test_admins_edit_details_and_members_cant(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}"
    saved = ok(
        client.patch(
            url,
            json={"name": "Juniper House", "joining": "admins", "version": 1},
            headers=world.auth("maya"),
        )
    )
    assert (saved["name"], saved["joining"], saved["version"]) == ("Juniper House", "admins", 2)
    assert world.actions(world.juniper) == ["access_changed"]  # joining; a name isn't audited
    assert "can’t change" in refused(
        client.patch(url, json={"name": "Theo's"}, headers=world.auth("theo")), 403
    )
    refused(client.patch(url, json={"name": "Mine"}, headers=world.auth("olive")), 404)


def test_saving_over_someone_elses_change_is_refused(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}"
    ok(client.patch(url, json={"description": "Ours", "version": 1}, headers=world.auth("leo")))
    detail = refused(
        client.patch(url, json={"description": "Mine", "version": 1}, headers=world.auth("maya")),
        409,
    )
    assert "Someone else changed" in detail
    assert ok(client.get(url, headers=world.auth("maya")))["description"] == "Ours"


def test_admins_change_the_permission_table(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}"
    saved = ok(
        client.patch(
            url,
            json={"permissions": {"postAnnouncements": "admin", "manageMembers": "admin"}},
            headers=world.auth("maya"),
        )
    )
    # manageMembers: admin is the default, so it isn't kept as a change.
    assert saved["permissions"] == {"postAnnouncements": "admin"}
    log = ok(client.get(f"{url}/audit", headers=world.auth("leo")))
    assert log[0]["text"] == "Maya changed “Post on the board” to admins and the owner"
    # Members can't, and there's no such permission as "fly".
    refused(client.patch(url, json={"permissions": {}}, headers=world.auth("theo")), 403)
    assert "fly" in refused(
        client.patch(url, json={"permissions": {"fly": "member"}}, headers=world.auth("leo")), 400
    )


def test_a_changed_permission_counts(client: TestClient, world: World) -> None:
    """Letting members manage members gives Theo the invite link controls."""
    url = f"{API}/spaces/{world.juniper.id}"
    refused(client.post(f"{url}/invite", headers=world.auth("theo")), 403)
    ok(
        client.patch(
            url, json={"permissions": {"manageMembers": "member"}}, headers=world.auth("leo")
        )
    )
    ok(client.post(f"{url}/invite", headers=world.auth("theo")))


# ─── Invite links ─────────────────────────────────────────────────────────


def test_who_sees_the_invite_link(client: TestClient, world: World) -> None:
    # Invite only (Juniper): every member. Ask to join (Aid): only those who manage members.
    assert code_of(client, world, world.juniper, "theo")
    assert code_of(client, world, world.aid, "grace")
    refused(client.get(f"{API}/spaces/{world.aid.id}/invite", headers=world.auth("leo")), 403)
    refused(client.get(f"{API}/spaces/{world.juniper.id}/invite", headers=world.auth("olive")), 404)


def test_a_new_link_replaces_the_old_and_off_is_off(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/invite"
    old = code_of(client, world, world.juniper)
    new = ok(client.post(url, headers=world.auth("maya")))["code"]
    assert new != old
    refused(client.get(f"{API}/invites/{old}"), 404)
    ok(client.get(f"{API}/invites/{new}"))
    refused(client.delete(url, headers=world.auth("theo")), 403)
    ok(client.delete(url, headers=world.auth("maya")), 204)
    assert client.get(url, headers=world.auth("leo")).json() == {"invite": None}
    refused(client.get(f"{API}/invites/{new}"), 404)
    assert world.actions(world.juniper) == ["invite_link_reset", "invite_link_turned_off"]


def test_opening_and_accepting_an_invite(client: TestClient, world: World) -> None:
    code = code_of(client, world, world.juniper)
    preview = ok(client.get(f"{API}/invites/{code.upper()}"))  # signed out; any case
    assert preview["space"]["name"] == "14 Juniper Lane"
    assert (preview["member_count"], preview["invited_by"]["name"], preview["role"]) == (
        3,
        "Leo",
        None,
    )
    refused(client.post(f"{API}/invites/{code}/accept"), 401)
    joined = ok(client.post(f"{API}/invites/{code}/accept", headers=world.auth("olive")))
    assert (joined["role"], joined["member_count"]) == ("member", 4)
    # Again: nothing changes. Already in: the preview says so.
    ok(client.post(f"{API}/invites/{code}/accept", headers=world.auth("olive")))
    assert ok(client.get(f"{API}/invites/{code}", headers=world.auth("maya")))["role"] == "admin"
    assert world.role(world.juniper, "olive") == "member"


def test_expired_and_wrong_links_dont_work(client: TestClient, world: World) -> None:
    code = code_of(client, world, world.juniper)
    invite = world.db.scalar(select(Invite).where(Invite.code == code))
    invite.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    world.db.commit()
    assert "doesn’t work" in refused(
        client.post(f"{API}/invites/{code}/accept", headers=world.auth("olive")), 404
    )
    refused(client.get(f"{API}/invites/nosuchcode123"), 404)
    assert world.role(world.juniper, "olive") is None


def test_new_links_follow_the_groups_expiry(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}"
    ok(client.patch(url, json={"invite_expiry": "never"}, headers=world.auth("leo")))
    assert ok(client.post(f"{url}/invite", headers=world.auth("leo")))["expires_at"] is None
    ok(client.patch(url, json={"invite_expiry": "1d"}, headers=world.auth("leo")))
    expires = ok(client.post(f"{url}/invite", headers=world.auth("leo")))["expires_at"]
    assert datetime.fromisoformat(expires) - datetime.now(UTC) <= timedelta(days=1)


def test_switching_to_invite_only_makes_a_link(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.aid.id}"
    ok(client.delete(f"{url}/invite", headers=world.auth("grace")), 204)
    ok(client.patch(url, json={"joining": "invite"}, headers=world.auth("grace")))
    assert code_of(client, world, world.aid, "leo")  # and every member may share it now


def test_guessing_codes_is_rate_limited(client: TestClient, world: World) -> None:
    for _ in range(ratelimit.invites_by_ip.limit):
        client.get(f"{API}/invites/guess")
    assert "Too many tries" in refused(client.get(f"{API}/invites/guess"), 429)


# ─── Joining a public group, or asking to ─────────────────────────────────


def test_asking_to_join_and_an_admin_says_yes(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.aid.id}"
    asked = ok(client.post(f"{url}/join", headers=world.auth("olive")))
    assert (asked["role"], asked["requested"]) == (None, True)
    # Leo is only a member: he can't see or answer requests.
    refused(client.get(f"{url}/join-requests", headers=world.auth("leo")), 403)
    refused(
        client.post(f"{url}/join-requests/{world.id('olive')}/accept", headers=world.auth("leo")),
        403,
    )
    waiting = ok(client.get(f"{url}/join-requests", headers=world.auth("grace")))
    assert [r["account"]["username"] for r in waiting] == ["olive"]
    ok(client.post(f"{url}/join-requests/{world.id('olive')}/accept", headers=world.auth("grace")))
    assert world.role(world.aid, "olive") == "member"
    assert ok(client.get(f"{url}/join-requests", headers=world.auth("grace"))) == []


def test_declining_and_withdrawing_requests(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.aid.id}"
    ok(client.post(f"{url}/join", headers=world.auth("olive")))
    refused(
        client.delete(f"{url}/join-requests/{world.id('olive')}", headers=world.auth("leo")), 403
    )
    ok(client.delete(f"{url}/join-requests/{world.id('olive')}", headers=world.auth("grace")), 204)
    assert world.role(world.aid, "olive") is None
    refused(
        client.delete(f"{url}/join-requests/{world.id('olive')}", headers=world.auth("grace")), 404
    )
    # Asking again, then taking it back.
    ok(client.post(f"{url}/join", headers=world.auth("olive")))
    ok(client.delete(f"{url}/join", headers=world.auth("olive")), 204)
    assert ok(client.get(f"{url}", headers=world.auth("olive")))["requested"] is False


def test_open_groups_join_right_away_and_others_dont(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.aid.id}"
    ok(client.patch(url, json={"joining": "open"}, headers=world.auth("grace")))
    assert ok(client.post(f"{url}/join", headers=world.auth("olive")))["role"] == "member"
    ok(client.patch(url, json={"joining": "admins"}, headers=world.auth("grace")))
    assert "admins" in refused(client.post(f"{url}/join", headers=world.auth("maya")), 403)
    ok(client.patch(url, json={"joining": "invite"}, headers=world.auth("grace")))
    assert "invite" in refused(client.post(f"{url}/join", headers=world.auth("maya")), 403)
    # A private group can't be found, let alone joined.
    refused(client.post(f"{API}/spaces/{world.juniper.id}/join", headers=world.auth("olive")), 404)


# ─── Roles ────────────────────────────────────────────────────────────────


def test_admins_and_the_owner_change_roles(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/members"
    ok(client.patch(f"{url}/{world.id('theo')}", json={"role": "admin"}, headers=world.auth("leo")))
    assert world.role(world.juniper, "theo") == "admin"
    # An admin can make another admin a member again.
    ok(
        client.patch(
            f"{url}/{world.id('theo')}", json={"role": "member"}, headers=world.auth("maya")
        )
    )
    assert world.role(world.juniper, "theo") == "member"
    log = ok(client.get(f"{API}/spaces/{world.juniper.id}/audit", headers=world.auth("maya")))
    assert [e["text"] for e in log] == ["Maya made Theo a member", "Leo made Theo an admin"]
    assert log[0]["details"] == {"from": "admin", "to": "member"}


def test_who_cant_change_roles(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/members"
    member = world.auth("theo")
    refused(client.patch(f"{url}/{world.id('maya')}", json={"role": "member"}, headers=member), 403)
    # Nobody changes the owner's role or their own; "owner" means handing it over.
    maya = world.auth("maya")
    assert "owner" in refused(
        client.patch(f"{url}/{world.id('leo')}", json={"role": "member"}, headers=maya), 403
    )
    assert "own role" in refused(
        client.patch(f"{url}/{world.id('maya')}", json={"role": "member"}, headers=maya), 403
    )
    assert "hand the group over" in refused(
        client.patch(
            f"{url}/{world.id('theo')}", json={"role": "owner"}, headers=world.auth("leo")
        ),
        400,
    )
    refused(client.patch(f"{url}/{world.id('olive')}", json={"role": "admin"}, headers=maya), 404)
    assert world.actions(world.juniper) == []


# ─── Removing, leaving ────────────────────────────────────────────────────


def test_removing_someone(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/members"
    ok(client.delete(f"{url}/{world.id('theo')}", headers=world.auth("maya")), 204)
    assert world.role(world.juniper, "theo") is None
    log = ok(client.get(f"{API}/spaces/{world.juniper.id}/audit", headers=world.auth("leo")))
    assert log[0]["text"] == "Maya removed Theo"


def test_who_cant_remove_whom(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/members"
    refused(client.delete(f"{url}/{world.id('maya')}", headers=world.auth("theo")), 403)
    assert "owner" in refused(
        client.delete(f"{url}/{world.id('leo')}", headers=world.auth("maya")), 403
    )
    # Even when members may manage members, they can't remove an admin.
    ok(
        client.patch(
            f"{API}/spaces/{world.juniper.id}",
            json={"permissions": {"manageMembers": "member"}},
            headers=world.auth("leo"),
        )
    )
    assert "remove an admin" in refused(
        client.delete(f"{url}/{world.id('maya')}", headers=world.auth("theo")), 403
    )
    assert world.role(world.juniper, "maya") == "admin"


def test_leaving(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/members"
    ok(client.delete(f"{url}/{world.id('theo')}", headers=world.auth("theo")), 204)
    assert world.role(world.juniper, "theo") is None
    assert world.actions(world.juniper) == []  # leaving isn't audited
    assert "Hand the group" in refused(
        client.delete(f"{url}/{world.id('leo')}", headers=world.auth("leo")), 409
    )


# ─── Handing over, deleting ───────────────────────────────────────────────


def test_the_owner_hands_the_group_over(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/owner"
    refused(
        client.post(url, json={"account_id": world.id("maya")}, headers=world.auth("maya")), 403
    )
    refused(
        client.post(url, json={"account_id": world.id("olive")}, headers=world.auth("leo")), 404
    )
    after = ok(client.post(url, json={"account_id": world.id("theo")}, headers=world.auth("leo")))
    assert after["role"] == "admin"
    assert (world.role(world.juniper, "theo"), world.role(world.juniper, "leo")) == (
        "owner",
        "admin",
    )
    log = ok(client.get(f"{API}/spaces/{world.juniper.id}/audit", headers=world.auth("theo")))
    assert log[0]["text"] == "Leo handed the group to Theo"


def test_only_the_owner_deletes(client: TestClient, world: World) -> None:
    db = world.db
    db.add(
        Event(
            space_id=world.juniper.id,
            title="House meeting",
            starts_at=datetime.now(UTC),
            time_zone="UTC",
        )
    )
    db.commit()
    url = f"{API}/spaces/{world.juniper.id}"
    assert "owner" in refused(client.delete(url, headers=world.auth("maya")), 403)
    ok(client.delete(url, headers=world.auth("leo")), 204)
    refused(client.get(url, headers=world.auth("leo")), 404)
    db.expire_all()
    assert db.scalars(select(Event).where(Event.space_id == world.juniper.id)).all() == []
    # The audit log keeps the entry, with the group's name.
    entry = db.scalar(select(AuditEntry).where(AuditEntry.space_id == world.juniper.id))
    assert (entry.action, entry.space_name) == ("group_deleted", "14 Juniper Lane")


# ─── The audit log ────────────────────────────────────────────────────────


def test_only_admins_and_the_owner_read_the_log(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/audit"
    assert ok(client.get(url, headers=world.auth("maya"))) == []
    assert "history" in refused(client.get(url, headers=world.auth("theo")), 403)
    refused(client.get(url, headers=world.auth("olive")), 404)


def test_access_changes_read_well(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}"
    ok(
        client.patch(
            url,
            json={"visibility": "public", "joining": "request", "invite_expiry": "7d"},
            headers=world.auth("leo"),
        )
    )
    log = ok(client.get(f"{url}/audit", headers=world.auth("leo")))
    assert log[0]["text"] == (
        "Leo made the group public and changed joining to “people ask to join” "
        "and made new invite links last a week"
    )


# ─── Inviting people already on 3den (Cycle 17) ─────────────────────────────


def invite(client: TestClient, world: World, who: str, space: Space, **body):
    return client.post(f"{API}/spaces/{space.id}/invitations", json=body, headers=world.auth(who))


def test_inviting_someone_on_3den(client: TestClient, world: World) -> None:
    # Juniper is invite only, so Theo (a member) can invite. Any case, with or without @.
    sent = ok(invite(client, world, "theo", world.juniper, username=" @Olive"), 201)
    assert (sent["account"]["name"], sent["invited_by"]["name"]) == ("Olive", "Theo")
    waiting = ok(
        client.get(f"{API}/spaces/{world.juniper.id}/invitations", headers=world.auth("leo"))
    )
    assert [w["account"]["username"] for w in waiting] == ["olive"]
    # Olive hears about it, and sees it with what she needs to decide.
    world.db.expire_all()
    note = world.db.scalar(
        select(Notification).where(Notification.account_id == world.people["olive"].id)
    )
    assert note is not None
    assert (note.kind, note.text, note.needs_you) == (
        "group_invited",
        "Theo invited you to 14 Juniper Lane",
        True,
    )
    [mine] = ok(client.get(f"{API}/me/invitations", headers=world.auth("olive")))
    assert (mine["space"]["name"], mine["member_count"], mine["invited_by"]["name"]) == (
        "14 Juniper Lane",
        3,
        "Theo",
    )
    assert mine["cover"]["kind"] == "none"
    # Saying yes: she's in, and the invitation is gone.
    joined = ok(
        client.post(f"{API}/me/invitations/{world.juniper.id}/accept", headers=world.auth("olive"))
    )
    assert (joined["role"], joined["member_count"]) == ("member", 4)
    assert ok(client.get(f"{API}/me/invitations", headers=world.auth("olive"))) == []
    assert (
        ok(client.get(f"{API}/spaces/{world.juniper.id}/invitations", headers=world.auth("leo")))
        == []
    )
    assert world.role(world.juniper, "olive") == "member"


def test_who_can_be_invited_and_by_whom(client: TestClient, world: World) -> None:
    assert "no one" in refused(invite(client, world, "leo", world.juniper, username="nobody"), 404)
    assert "Say who" in refused(invite(client, world, "leo", world.juniper), 400)
    assert "in the group already" in refused(
        invite(client, world, "leo", world.juniper, username="maya"), 400
    )
    ok(invite(client, world, "leo", world.juniper, account_id=world.id("olive")), 201)
    assert "invited already" in refused(
        invite(client, world, "maya", world.juniper, username="olive"), 400
    )
    # Outsiders can't, and in a group that asks to join, only those who manage members can.
    refused(invite(client, world, "olive", world.juniper, username="grace"), 404)
    refused(invite(client, world, "leo", world.aid, username="olive"), 403)
    # Someone who blocked you looks like no one at all.
    world.db.add(Block(account_id=world.people["theo"].id, blocked_id=world.people["grace"].id))
    world.db.commit()
    refused(invite(client, world, "grace", world.aid, username="theo"), 404)
    ok(invite(client, world, "grace", world.aid, username="maya"), 201)


def test_cancelling_and_saying_no(client: TestClient, world: World) -> None:
    gone = f"{API}/spaces/{world.juniper.id}/invitations/{world.id('olive')}"
    ok(invite(client, world, "maya", world.juniper, username="olive"), 201)
    # Theo didn't send it and doesn't manage members; Maya sent it.
    assert "cancel" in refused(client.delete(gone, headers=world.auth("theo")), 403)
    ok(client.delete(gone, headers=world.auth("maya")), 204)
    refused(client.delete(gone, headers=world.auth("maya")), 404)
    assert ok(client.get(f"{API}/me/invitations", headers=world.auth("olive"))) == []
    # Invited again, and she says no.
    ok(invite(client, world, "theo", world.juniper, username="olive"), 201)
    mine = f"{API}/me/invitations/{world.juniper.id}"
    ok(client.delete(mine, headers=world.auth("olive")), 204)
    refused(client.post(f"{mine}/accept", headers=world.auth("olive")), 404)
    assert world.role(world.juniper, "olive") is None


def test_joining_by_link_clears_the_invitation(client: TestClient, world: World) -> None:
    ok(invite(client, world, "theo", world.juniper, username="olive"), 201)
    code = code_of(client, world, world.juniper)
    ok(client.post(f"{API}/invites/{code}/accept", headers=world.auth("olive")))
    assert ok(client.get(f"{API}/me/invitations", headers=world.auth("olive"))) == []


def test_people_to_invite_come_from_your_other_groups(client: TestClient, world: World) -> None:
    url = f"{API}/spaces/{world.juniper.id}/people-to-invite"
    # Leo's other group is Eastside Mutual Aid: Grace is there, and not in Juniper.
    assert [p["username"] for p in ok(client.get(url, headers=world.auth("leo")))] == ["grace"]
    ok(invite(client, world, "leo", world.juniper, username="grace"), 201)
    assert ok(client.get(url, headers=world.auth("leo"))) == []
    # Theo's only group is Juniper: nobody to suggest.
    assert ok(client.get(url, headers=world.auth("theo"))) == []
    refused(client.get(url, headers=world.auth("olive")), 404)


def test_invitations_are_live(world: World) -> None:
    invitation = SpaceInvitation(space_id=world.juniper.id, account_id=world.people["olive"].id)
    [key] = changes._keys(invitation)
    assert key == ("space", str(world.juniper.id), world.id("olive"))
    [(people, message)] = changes.messages(world.db, {key})
    assert world.id("olive") in people and world.id("theo") in people
    assert message == {"t": "space", "space": str(world.juniper.id)}
