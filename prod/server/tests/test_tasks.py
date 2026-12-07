"""Tasks (Cycle 11): lists, tasks, taking one on, repeats, Remind me, Home.

The same world as test_events.py: Leo owns 14 Juniper Lane (private), where
Maya is an admin; Grace runs Eastside Mutual Aid (public), where Leo is a
member. Olive is in neither.
"""

from datetime import UTC, date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.notifications.models import Job, Notification
from app.tasks import reminders
from app.tasks.models import Task, TaskReminder
from app.tasks.rules import next_due
from tests.event_world import World

API = "/api/v1"


def new_list(client: TestClient, world: World, who: str, space, name: str = "Chores") -> dict:
    response = client.post(
        f"{API}/spaces/{space.id}/task-lists", json={"name": name}, headers=world.auth(who)
    )
    assert response.status_code == 201, response.text
    return response.json()


def new_task(client: TestClient, world: World, who: str, task_list: dict, **fields) -> dict:
    response = client.post(
        f"{API}/task-lists/{task_list['id']}/tasks",
        json={"text": "Fix the porch light", **fields},
        headers=world.auth(who),
    )
    assert response.status_code == 201, response.text
    return response.json()


def ids(world: World, *names: str) -> list[str]:
    return [str(world.people[name].id) for name in names]


def notifications(db: Session, kind: str) -> list[Notification]:
    db.expire_all()
    return list(db.scalars(select(Notification).where(Notification.kind == kind)))


@pytest.fixture
def chores(client: TestClient, world: World) -> dict:
    """Juniper's list, made by Maya (an admin)."""
    return new_list(client, world, "maya", world.juniper)


# ─── Lists ───────────────────────────────────────────────────────────────────


def test_members_see_a_groups_lists(client: TestClient, world: World, chores: dict) -> None:
    new_task(client, world, "maya", chores)
    response = client.get(f"{API}/spaces/{world.juniper.id}/task-lists", headers=world.auth("leo"))
    assert response.status_code == 200, response.text
    [found] = response.json()
    assert found["name"] == "Chores" and [t["text"] for t in found["tasks"]] == [
        "Fix the porch light"
    ]
    assert found["allowed"] == {"add": True, "manage": True}  # Leo owns the group


def test_outsiders_dont(client: TestClient, world: World, chores: dict) -> None:
    olive = client.get(f"{API}/spaces/{world.juniper.id}/task-lists", headers=world.auth("olive"))
    assert olive.status_code == 404  # a private group: as if it weren't there
    tasks = client.post(
        f"{API}/task-lists/{chores['id']}/tasks",
        json={"text": "Sneak in"},
        headers=world.auth("olive"),
    )
    assert tasks.status_code == 404


def test_a_public_groups_visitors_dont_either(client: TestClient, world: World) -> None:
    new_list(client, world, "grace", world.aid)
    response = client.get(f"{API}/spaces/{world.aid.id}/task-lists", headers=world.auth("olive"))
    assert response.status_code == 403


def test_making_a_list_needs_edit_homepage(client: TestClient, world: World) -> None:
    response = client.post(
        f"{API}/spaces/{world.aid.id}/task-lists", json={"name": "Mine"}, headers=world.auth("leo")
    )
    assert response.status_code == 403  # Leo is only a member of Mutual Aid
    assert new_list(client, world, "grace", world.aid)["allowed"]["manage"]


def test_a_list_sent_twice_is_made_once(client: TestClient, world: World) -> None:
    body = {"id": "01930000-0000-7000-8000-000000000001", "name": "Chores"}
    for _ in range(2):
        response = client.post(
            f"{API}/spaces/{world.juniper.id}/task-lists", json=body, headers=world.auth("maya")
        )
        assert response.status_code == 201, response.text
    found = client.get(f"{API}/spaces/{world.juniper.id}/task-lists", headers=world.auth("maya"))
    assert len(found.json()) == 1


def test_renaming_and_deleting_a_list(client: TestClient, world: World) -> None:
    aid_list = new_list(client, world, "grace", world.aid)
    renamed = client.patch(
        f"{API}/task-lists/{aid_list['id']}", json={"name": "Pantry"}, headers=world.auth("leo")
    )
    assert renamed.status_code == 403  # a member can't
    board = client.patch(
        f"{API}/task-lists/{aid_list['id']}",
        json={"board": {"view": "board", "columns": [{"id": "c1", "title": "To do"}]}},
        headers=world.auth("leo"),
    )
    assert board.status_code == 200, board.text  # but the Board view is anyone's to save
    renamed = client.patch(
        f"{API}/task-lists/{aid_list['id']}", json={"name": "Pantry"}, headers=world.auth("grace")
    )
    assert renamed.json()["name"] == "Pantry"
    assert (
        client.delete(f"{API}/task-lists/{aid_list['id']}", headers=world.auth("leo")).status_code
        == 403
    )
    assert (
        client.delete(f"{API}/task-lists/{aid_list['id']}", headers=world.auth("grace")).status_code
        == 204
    )
    gone = client.get(f"{API}/spaces/{world.aid.id}/task-lists", headers=world.auth("grace"))
    assert gone.json() == []


def test_your_own_list_is_made_once_and_only_yours(client: TestClient, world: World) -> None:
    first = client.get(f"{API}/me/task-list", headers=world.auth("leo")).json()
    again = client.get(f"{API}/me/task-list", headers=world.auth("leo")).json()
    assert first["id"] == again["id"] and first["name"] == "My tasks" and first["space"] is None
    new_task(client, world, "leo", first, text="Call the dentist")
    peek = client.post(
        f"{API}/task-lists/{first['id']}/tasks", json={"text": "Hi"}, headers=world.auth("maya")
    )
    assert peek.status_code == 404
    other = client.post(
        f"{API}/task-lists/{first['id']}/tasks",
        json={"text": "Do this", "assignees": ids(world, "maya")},
        headers=world.auth("leo"),
    )
    assert other.status_code == 400  # only yours
    assert (
        client.delete(f"{API}/task-lists/{first['id']}", headers=world.auth("leo")).status_code
        == 400
    )


# ─── Tasks ───────────────────────────────────────────────────────────────────


def test_a_task_with_everything(client: TestClient, world: World, chores: dict) -> None:
    task = new_task(
        client,
        world,
        "maya",
        chores,
        due="2026-12-12",
        priority="high",
        notes="The bulb is in the hall closet",
        subtasks=[{"id": "s1", "text": "Find the ladder"}],
        repeat="weekly",
    )
    assert task["due"] == "2026-12-12" and task["priority"] == "high"
    assert task["subtasks"] == [{"id": "s1", "text": "Find the ladder", "done": False}]
    assert task["created_by"]["username"] == "maya" and task["allowed"] == {"edit": True}


def test_a_task_needs_words(client: TestClient, world: World, chores: dict) -> None:
    response = client.post(
        f"{API}/task-lists/{chores['id']}/tasks", json={"text": "  "}, headers=world.auth("maya")
    )
    assert response.status_code == 422


def test_any_member_can_change_a_task(client: TestClient, world: World, chores: dict) -> None:
    task = new_task(client, world, "maya", chores)
    response = client.patch(
        f"{API}/tasks/{task['id']}",
        json={"version": task["version"], "text": "Fix both porch lights", "priority": "low"},
        headers=world.auth("leo"),
    )
    assert response.status_code == 200, response.text
    changed = response.json()
    assert changed["text"] == "Fix both porch lights" and changed["version"] == task["version"] + 1
    assert changed["updated_by"]["username"] == "leo"
    olive = client.patch(
        f"{API}/tasks/{task['id']}",
        json={"version": changed["version"], "text": "x"},
        headers=world.auth("olive"),
    )
    assert olive.status_code == 404


def test_changing_an_old_version_is_a_conflict(
    client: TestClient, world: World, chores: dict
) -> None:
    task = new_task(client, world, "maya", chores)
    client.patch(
        f"{API}/tasks/{task['id']}",
        json={"version": 1, "text": "Maya's"},
        headers=world.auth("maya"),
    )
    response = client.patch(
        f"{API}/tasks/{task['id']}", json={"version": 1, "text": "Leo's"}, headers=world.auth("leo")
    )
    assert response.status_code == 409
    assert response.json()["task"]["text"] == "Maya's"


def test_clearing_the_due_date(client: TestClient, world: World, chores: dict) -> None:
    task = new_task(client, world, "maya", chores, due="2026-12-12")
    response = client.patch(
        f"{API}/tasks/{task['id']}",
        json={"version": 1, "clear": ["due"]},
        headers=world.auth("maya"),
    )
    assert response.json()["due"] is None


def test_ticking_off_and_back(client: TestClient, world: World, chores: dict) -> None:
    task = new_task(client, world, "maya", chores)
    done = client.put(
        f"{API}/tasks/{task['id']}/done", json={"done": True}, headers=world.auth("leo")
    )
    assert done.json()["done"] and done.json()["done_by"] == ids(world, "leo")[0]
    assert done.json()["version"] == task["version"]  # ticking off never clashes with an edit
    undone = client.put(
        f"{API}/tasks/{task['id']}/done", json={"done": False}, headers=world.auth("leo")
    )
    assert not undone.json()["done"] and undone.json()["done_at"] is None


def test_a_repeating_task_comes_back(client: TestClient, world: World, chores: dict) -> None:
    task = new_task(
        client, world, "maya", chores, due="2026-12-07", repeat="weekly",
        subtasks=[{"id": "s1", "text": "Bins out", "done": True}],
    )  # fmt: skip
    done = client.put(
        f"{API}/tasks/{task['id']}/done", json={"done": True}, headers=world.auth("leo")
    ).json()
    assert not done["done"] and done["due"] == "2026-12-14" and done["done_count"] == 1
    assert done["subtasks"][0]["done"] is False
    undo = client.put(
        f"{API}/tasks/{task['id']}/done", json={"done": False}, headers=world.auth("leo")
    ).json()
    assert undo["due"] == "2026-12-07" and undo["done_count"] == 0


def test_next_due_dates() -> None:
    assert next_due(date(2026, 12, 7), "daily", date(2026, 1, 1)) == date(2026, 12, 8)
    assert next_due(date(2026, 1, 31), "monthly", date(2026, 1, 1)) == date(2026, 2, 28)
    assert next_due(date(2026, 12, 15), "monthly", date(2026, 1, 1)) == date(2027, 1, 15)
    assert next_due(None, "weekly", date(2026, 12, 7)) == date(2026, 12, 14)  # from today


def test_deleting_and_undo(client: TestClient, world: World, chores: dict) -> None:
    task = new_task(client, world, "maya", chores)
    assert (
        client.delete(f"{API}/tasks/{task['id']}", headers=world.auth("olive")).status_code == 404
    )
    assert client.delete(f"{API}/tasks/{task['id']}", headers=world.auth("leo")).status_code == 204
    lists = client.get(
        f"{API}/spaces/{world.juniper.id}/task-lists", headers=world.auth("maya")
    ).json()
    assert lists[0]["tasks"] == []
    stale = client.patch(
        f"{API}/tasks/{task['id']}", json={"version": 1, "text": "x"}, headers=world.auth("maya")
    )
    assert stale.status_code == 409 and stale.json()["task"]["deleted_at"]
    back = client.post(f"{API}/tasks/{task['id']}/restore", headers=world.auth("maya"))
    assert back.status_code == 200 and back.json()["deleted_at"] is None


def test_a_task_sent_twice_is_made_once(client: TestClient, world: World, chores: dict) -> None:
    body = {"id": "01930000-0000-7000-8000-000000000002", "text": "Once"}
    for _ in range(2):
        response = client.post(
            f"{API}/task-lists/{chores['id']}/tasks", json=body, headers=world.auth("maya")
        )
        assert response.status_code == 201, response.text
    lists = client.get(
        f"{API}/spaces/{world.juniper.id}/task-lists", headers=world.auth("maya")
    ).json()
    assert len(lists[0]["tasks"]) == 1


# ─── People on a task ────────────────────────────────────────────────────────


def test_assigning_someone_asks_them(
    client: TestClient, world: World, db: Session, chores: dict
) -> None:
    task = new_task(
        client, world, "maya", chores, due="2026-12-12", assignees=ids(world, "leo", "maya")
    )
    people = {a["account"]["username"]: a["accepted"] for a in task["assignees"]}
    assert people == {"leo": False, "maya": True}  # Maya put herself on it
    [asked] = notifications(db, "task_assigned")
    assert asked.account_id == world.people["leo"].id
    assert (
        asked.text
        == "Maya asked you to do “Fix the porch light” (14 Juniper Lane) · due Sat, Dec 12"
    )
    assert asked.task_id is not None and asked.data["task_list_id"] == chores["id"]
    assert {j.kind for j in db.scalars(select(Job))} == {"email"}  # needs you (no phone here)


def test_only_members_can_be_assigned(client: TestClient, world: World, chores: dict) -> None:
    response = client.post(
        f"{API}/task-lists/{chores['id']}/tasks",
        json={"text": "x", "assignees": ids(world, "olive")},
        headers=world.auth("maya"),
    )
    assert response.status_code == 400


def test_the_bell_shows_yes_and_no_until_you_answer(
    client: TestClient, world: World, chores: dict
) -> None:
    task = new_task(client, world, "maya", chores, assignees=ids(world, "leo"))
    [line] = client.get(f"{API}/me/notifications", headers=world.auth("leo")).json()["lines"]
    assert line["kind"] == "task_assigned" and line["waiting"] and line["task_id"] == task["id"]
    assert line["task_list_id"] == chores["id"]
    yes = client.put(
        f"{API}/tasks/{task['id']}/me", json={"answer": "yes"}, headers=world.auth("leo")
    )
    assert yes.json()["assignees"][0]["accepted"] is True
    [line] = client.get(f"{API}/me/notifications", headers=world.auth("leo")).json()["lines"]
    assert not line["waiting"]


def test_saying_no_takes_you_off_and_tells_who_asked(
    client: TestClient, world: World, db: Session, chores: dict
) -> None:
    task = new_task(client, world, "maya", chores, assignees=ids(world, "leo"))
    no = client.put(
        f"{API}/tasks/{task['id']}/me", json={"answer": "no"}, headers=world.auth("leo")
    )
    assert no.json()["assignees"] == []
    [declined] = notifications(db, "task_declined")
    assert declined.account_id == world.people["maya"].id and not declined.needs_you
    assert declined.text.startswith("Leo passed on “Fix the porch light”")


def test_taking_a_task_and_leaving_it(
    client: TestClient, world: World, db: Session, chores: dict
) -> None:
    task = new_task(client, world, "maya", chores)
    took = client.put(
        f"{API}/tasks/{task['id']}/me", json={"answer": "yes"}, headers=world.auth("leo")
    )
    assert [(a["account"]["username"], a["accepted"]) for a in took.json()["assignees"]] == [
        ("leo", True)
    ]
    left = client.put(
        f"{API}/tasks/{task['id']}/me", json={"answer": "no"}, headers=world.auth("leo")
    )
    assert left.json()["assignees"] == []
    assert notifications(db, "task_declined") == []  # nobody asked him, so nobody hears
    olive = client.put(
        f"{API}/tasks/{task['id']}/me", json={"answer": "yes"}, headers=world.auth("olive")
    )
    assert olive.status_code == 404


def test_changing_the_people_asks_only_the_new_ones(
    client: TestClient, world: World, db: Session, chores: dict
) -> None:
    task = new_task(client, world, "maya", chores, assignees=ids(world, "leo"))
    response = client.patch(
        f"{API}/tasks/{task['id']}",
        json={"version": task["version"], "assignees": ids(world, "leo", "maya")},
        headers=world.auth("maya"),
    )
    assert response.status_code == 200, response.text
    assert len(notifications(db, "task_assigned")) == 1  # Leo, once; Maya put herself on


# ─── Remind me ───────────────────────────────────────────────────────────────


def test_remind_me(client: TestClient, world: World, db: Session, chores: dict) -> None:
    today = datetime.now(UTC).date()
    task = new_task(
        client, world, "maya", chores, due=today.isoformat(), assignees=ids(world, "leo")
    )
    set_it = client.put(
        f"{API}/tasks/{task['id']}/reminder",
        json={"lead": "morning", "time_zone": "UTC"},
        headers=world.auth("leo"),
    )
    assert set_it.json()["my_reminder"] == "morning"
    # 9 am UTC today may not have come yet: make it a reminder for 9 hours ago.
    db.execute(update(Task).where(Task.id == task["id"]).values(due=today))
    db.commit()
    now = datetime.now(UTC)
    if now.hour < 9:
        db.execute(update(TaskReminder).values(time_zone="Pacific/Kiritimati"))  # UTC+14
        db.commit()
    assert reminders.send_due(db) == 1
    assert reminders.send_due(db) == 0  # once for each due date
    [due] = notifications(db, "task_due")
    assert due.account_id == world.people["leo"].id
    assert due.text == "Reminder: “Fix the porch light” is due today (14 Juniper Lane)"


def test_no_reminder_for_a_task_thats_done(
    client: TestClient, world: World, db: Session, chores: dict
) -> None:
    yesterday = (datetime.now(UTC) - timedelta(days=1)).date()
    task = new_task(client, world, "maya", chores, due=yesterday.isoformat())
    client.put(
        f"{API}/tasks/{task['id']}/reminder",
        json={"lead": "evening", "time_zone": "UTC"},
        headers=world.auth("maya"),
    )
    assert reminders.send_due(db) == 0  # its day has ended
    off = client.put(
        f"{API}/tasks/{task['id']}/reminder", json={"lead": None}, headers=world.auth("maya")
    )
    assert off.json()["my_reminder"] is None


# ─── Home ────────────────────────────────────────────────────────────────────


def test_home_has_your_tasks_and_ones_to_take(
    client: TestClient, world: World, chores: dict
) -> None:
    mine = client.get(f"{API}/me/task-list", headers=world.auth("leo")).json()
    new_task(client, world, "leo", mine, text="Call the dentist")
    new_task(client, world, "maya", chores, text="Asked of Leo", assignees=ids(world, "leo"))
    new_task(client, world, "maya", chores, text="Nobody's yet")
    done = new_task(client, world, "maya", chores, text="Done already", assignees=ids(world, "leo"))
    client.put(f"{API}/tasks/{done['id']}/done", json={"done": True}, headers=world.auth("maya"))
    home = client.get(f"{API}/me/home", headers=world.auth("leo")).json()
    assert {t["task"]["text"] for t in home["my_tasks"]} == {"Call the dentist", "Asked of Leo"}
    assert [t["task"]["text"] for t in home["tasks_to_take"]] == ["Nobody's yet"]
    take = next(t for t in home["tasks_to_take"])
    assert take["list_name"] == "Chores" and take["space"]["name"] == "14 Juniper Lane"
    olive = client.get(f"{API}/me/home", headers=world.auth("olive")).json()
    assert olive["my_tasks"] == [] and olive["tasks_to_take"] == []
