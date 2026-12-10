"""A group's page (Cycle 12): reading it, saving it, Documents, and who may.

The same world as test_events.py: Leo owns 14 Juniper Lane (private), where
Maya is an admin; Grace runs Eastside Mutual Aid (public), where Leo is a
plain member. Olive is in neither.
"""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.live import changes
from app.pages.clean import clean_html, plain_text
from app.pages.models import Page
from tests.event_world import World

API = "/api/v1"


def page(client: TestClient, world: World, who: str, space) -> dict:
    response = client.get(f"{API}/spaces/{space.id}/page", headers=world.auth(who))
    assert response.status_code == 200, response.text
    return response.json()


def to_send(found: dict) -> dict:
    """A page as an app sends it back."""
    return {
        "version": found["version"],
        "tabs": found["tabs"],
        "cover": found["cover"],
        "modules": [
            {k: m[k] for k in ("id", "type", "title", "span", "rows", "tab", "list_id")}
            for m in found["modules"]
        ],
    }


def save(client: TestClient, world: World, who: str, space, body: dict):
    return client.put(f"{API}/spaces/{space.id}/page", json=body, headers=world.auth(who))


def with_document(client: TestClient, world: World) -> tuple[dict, dict]:
    """Maya adds a Document to Juniper's page: (the page, the module)."""
    body = to_send(page(client, world, "maya", world.juniper))
    body["modules"].append({"id": "mod-notes", "type": "note", "title": "House rules"})
    response = save(client, world, "maya", world.juniper, body)
    assert response.status_code == 200, response.text
    saved = response.json()
    return saved, next(m for m in saved["modules"] if m["id"] == "mod-notes")


# ─── Reading ─────────────────────────────────────────────────────────────────


def test_a_new_page_has_todays_three_modules(client: TestClient, world: World) -> None:
    found = page(client, world, "leo", world.juniper)
    assert found["tabs"] == [{"id": "home", "name": "Home"}]
    assert [(m["type"], m["title"], m["span"]) for m in found["modules"]] == [
        ("upnext", "Up next", 12),
        ("events", "Upcoming events", 8),
        ("calendar", "Calendar", 4),
    ]
    assert found["modules"][2]["id"] == f"{world.juniper.id}--calendar"
    assert found["cover"] == {
        "kind": "none",
        "preset": "",
        "file_id": None,
        "small_file_id": None,
        "height": "short",
    }
    assert found["allowed"] == {"edit": True, "customize": True}


def test_lists_made_before_the_page_are_on_it(client: TestClient, world: World) -> None:
    made = client.post(
        f"{API}/spaces/{world.juniper.id}/task-lists",
        json={"name": "Chores", "add_to_page": False},
        headers=world.auth("maya"),
    ).json()
    found = page(client, world, "leo", world.juniper)
    tasks = found["modules"][-1]
    assert (tasks["type"], tasks["title"], tasks["list_id"]) == ("todo", "Chores", made["id"])


def test_outsiders_and_plain_members(client: TestClient, world: World) -> None:
    olive = client.get(f"{API}/spaces/{world.juniper.id}/page", headers=world.auth("olive"))
    assert olive.status_code == 404  # private: as if it weren't there
    outsider = client.get(f"{API}/spaces/{world.aid.id}/page", headers=world.auth("olive"))
    assert outsider.status_code == 403  # public, but members only for now
    leo = page(client, world, "leo", world.aid)  # a plain member
    assert leo["allowed"] == {"edit": False, "customize": False}
    body = to_send(leo)
    body["modules"].pop(0)
    assert save(client, world, "leo", world.aid, body).status_code == 403


# ─── Saving ──────────────────────────────────────────────────────────────────


def test_tabs_modules_and_sizes(client: TestClient, world: World) -> None:
    body = to_send(page(client, world, "maya", world.juniper))
    body["tabs"].append({"id": "tab-house", "name": "House"})
    upnext = body["modules"][0]
    upnext["tab"], upnext["span"], upnext["rows"] = "tab-house", 2, 99  # too small, too tall
    body["modules"][1]["title"] = "What’s on"
    response = save(client, world, "maya", world.juniper, body)
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["version"] == body["version"] + 1
    assert saved["updated_by"]["name"] == "Maya"
    # Home's modules first, then House's.
    assert [(m["type"], m["tab"]) for m in saved["modules"]] == [
        ("events", "home"),
        ("calendar", "home"),
        ("upnext", "tab-house"),
    ]
    assert (saved["modules"][2]["span"], saved["modules"][2]["rows"]) == (3, 40)
    assert saved["modules"][0]["title"] == "What’s on"
    assert page(client, world, "leo", world.juniper) == saved  # the same for everyone


def test_removing_a_tab_and_sending_nothing_new(client: TestClient, world: World) -> None:
    found = page(client, world, "maya", world.juniper)
    same = save(client, world, "maya", world.juniper, to_send(found)).json()
    assert same["version"] == found["version"]  # nothing changed, nothing saved
    body = to_send(found)
    body["modules"][0]["tab"] = "gone"  # a tab that isn't there: Home
    saved = save(client, world, "maya", world.juniper, body).json()
    assert saved["version"] == found["version"]
    assert {m["tab"] for m in saved["modules"]} == {"home"}


def test_a_page_someone_else_saved_first(client: TestClient, world: World) -> None:
    body = to_send(page(client, world, "maya", world.juniper))
    leos = dict(body, tabs=[*body["tabs"], {"id": "tab-l", "name": "Leo’s"}])
    assert save(client, world, "leo", world.juniper, leos).status_code == 200
    mayas = dict(body, tabs=[*body["tabs"], {"id": "tab-m", "name": "Maya’s"}])
    response = save(client, world, "maya", world.juniper, mayas)
    assert response.status_code == 409
    assert [t["name"] for t in response.json()["page"]["tabs"]] == ["Home", "Leo’s"]


def test_what_the_server_wont_keep(client: TestClient, world: World) -> None:
    body = to_send(page(client, world, "maya", world.juniper))

    def refused(change) -> str:
        sent = to_send(page(client, world, "maya", world.juniper))
        change(sent)
        response = save(client, world, "maya", world.juniper, sent)
        assert response.status_code in (400, 422), response.text
        return str(response.json()["detail"])

    assert "Home" in refused(lambda b: b["tabs"].insert(0, {"id": "tab-x", "name": "X"}))
    assert "Calendar" in refused(lambda b: b["modules"].pop())  # the Calendar
    assert "list" in refused(lambda b: b["modules"].append({"id": "m1", "type": "todo"}))
    assert "same id" in refused(lambda b: b["modules"].append(dict(b["modules"][0])))
    refused(lambda b: b["modules"].append({"id": "m2", "type": "budget"}))
    refused(lambda b: b["modules"].append({"id": "bad id!", "type": "note"}))
    assert page(client, world, "maya", world.juniper)["version"] == body["version"]


def test_the_cover_needs_customize_appearance(
    client: TestClient, world: World, db: Session
) -> None:
    body = to_send(page(client, world, "maya", world.juniper))
    body["cover"] = {"kind": "preset", "preset": "meadow", "height": "tall"}
    saved = save(client, world, "maya", world.juniper, body).json()
    assert saved["cover"] == {
        "kind": "preset",
        "preset": "meadow",
        "file_id": None,
        "small_file_id": None,
        "height": "tall",
    }
    world.juniper.permissions = {"customizeAppearance": "owner"}
    db.commit()
    again = to_send(page(client, world, "maya", world.juniper))
    again["cover"] = {"kind": "none"}
    assert save(client, world, "maya", world.juniper, again).status_code == 403


def test_removing_a_module_and_undo(client: TestClient, world: World) -> None:
    _, notes = with_document(client, world)
    client.put(
        f"{API}/spaces/{world.juniper.id}/page/modules/mod-notes/document",
        json={"version": 1, "title": "Rules", "html": "<p>Quiet after 10.</p>"},
        headers=world.auth("maya"),
    )
    body = to_send(page(client, world, "maya", world.juniper))
    body["modules"] = [m for m in body["modules"] if m["id"] != "mod-notes"]
    removed = save(client, world, "maya", world.juniper, body).json()
    assert "mod-notes" not in [m["id"] for m in removed["modules"]]
    # Undo on the website sends it back.
    body = to_send(removed | {"modules": [*removed["modules"], notes]})
    back = save(client, world, "maya", world.juniper, body).json()
    restored = next(m for m in back["modules"] if m["id"] == "mod-notes")
    assert restored["document"]["html"] == "<p>Quiet after 10.</p>"  # words and all


# ─── Tasks modules ───────────────────────────────────────────────────────────


def test_a_list_made_on_the_phone_goes_on_the_page(client: TestClient, world: World) -> None:
    page(client, world, "maya", world.juniper)
    made = client.post(
        f"{API}/spaces/{world.juniper.id}/task-lists",
        json={"name": "Shopping"},
        headers=world.auth("maya"),
    ).json()
    found = page(client, world, "leo", world.juniper)
    assert found["modules"][-1]["list_id"] == made["id"]
    assert found["modules"][-1]["id"] == f"tasks-{made['id']}"
    # Renaming the module renames the list.
    body = to_send(found)
    body["modules"][-1]["title"] = "Groceries"
    saved = save(client, world, "maya", world.juniper, body).json()
    assert saved["modules"][-1]["title"] == "Groceries"
    lists = client.get(
        f"{API}/spaces/{world.juniper.id}/task-lists", headers=world.auth("leo")
    ).json()
    assert [entry["name"] for entry in lists] == ["Groceries"]
    # Deleting the list for everyone takes its module off the page.
    client.delete(f"{API}/task-lists/{made['id']}", headers=world.auth("maya"))
    after = page(client, world, "leo", world.juniper)
    assert all(m["type"] != "todo" for m in after["modules"])
    assert after["version"] > saved["version"]


def test_a_tasks_module_needs_this_groups_list(client: TestClient, world: World) -> None:
    elsewhere = client.post(
        f"{API}/spaces/{world.aid.id}/task-lists",
        json={"name": "Pantry", "add_to_page": False},
        headers=world.auth("grace"),
    ).json()
    body = to_send(page(client, world, "maya", world.juniper))
    body["modules"].append({"id": "tasks-x", "type": "todo", "list_id": elsewhere["id"]})
    assert save(client, world, "maya", world.juniper, body).status_code == 400


# ─── Documents ───────────────────────────────────────────────────────────────


def test_writing_in_a_document(client: TestClient, world: World) -> None:
    _, notes = with_document(client, world)
    assert notes["document"]["version"] == 1 and notes["document"]["html"] == ""
    url = f"{API}/spaces/{world.juniper.id}/page/modules/mod-notes/document"
    html = '<h3>Rules</h3><p onclick="x()">Quiet <b>after</b> 10.</p><script>bad()</script>'
    response = client.put(
        url, json={"version": 1, "title": "House rules", "html": html}, headers=world.auth("maya")
    )
    assert response.status_code == 200, response.text
    saved = response.json()
    assert saved["html"] == "<h3>Rules</h3><p>Quiet <b>after</b> 10.</p>"
    assert saved["preview"] == "Rules\nQuiet after 10."
    assert saved["version"] == 2 and saved["edited_by"]["name"] == "Maya"
    # Leo, still on version 1, is told and given Maya's.
    clash = client.put(url, json={"version": 1, "html": "<p>Mine</p>"}, headers=world.auth("leo"))
    assert clash.status_code == 409
    assert clash.json()["document"]["html"] == saved["html"]
    # A plain member can't write in one.
    elsewhere = client.put(
        f"{API}/spaces/{world.aid.id}/page/modules/mod-notes/document",
        json={"version": 1, "html": "<p>Hi</p>"},
        headers=world.auth("leo"),
    )
    assert elsewhere.status_code == 403


def test_cleaning_html() -> None:
    assert clean_html('<a href="javascript:alert(1)">x</a>') == "<a>x</a>"
    assert clean_html('<a href="https://3den.app" target="_blank">x</a>') == (
        '<a href="https://3den.app">x</a>'
    )
    assert clean_html('<ul class="checklist"><li data-checked="true">Milk</li></ul>') == (
        '<ul class="checklist"><li data-checked="true">Milk</li></ul>'
    )
    mention = '<span class="mention" data-username="maya" contenteditable="false">@Maya</span>'
    assert clean_html(mention) == mention
    assert clean_html('<p style="color:red">x</p><p style="text-align: center">y</p>') == (
        '<p>x</p><p style="text-align: center">y</p>'
    )
    assert clean_html("<img src=x onerror=alert(1)><style>p{}</style>Hi") == "Hi"
    assert clean_html("<p><b>open") == "<p><b>open</b></p>"  # closed for you
    assert clean_html("<p>1 &lt; 2 &amp; 3</p>") == "<p>1 &lt; 2 &amp; 3</p>"
    assert plain_text("<ul><li>One</li><li>Two</li></ul>") == "One\nTwo"


def test_live_page_messages(world: World, db: Session) -> None:
    assert changes._keys(Page(space_id=world.juniper.id)) == [("page", str(world.juniper.id))]
    [(people, message)] = changes.messages(db, {("page", str(world.juniper.id))})
    assert message == {"t": "page", "space": str(world.juniper.id)}
    assert sorted(people) == sorted(str(world.people[n].id) for n in ("leo", "maya"))
