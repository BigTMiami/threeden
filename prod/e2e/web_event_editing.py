"""Browser check of making and editing events in a server group (Cycle 7).

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
Two browsers, as two people in 14 Juniper Lane:

  1. Maya adds an event on the group's Calendar; it's on the server, and
     Leo's browser shows it.
  2. Both edit at once (Maya's edits go straight to the API, standing in
     for her other browser):
       - different fields: Leo's change goes on top of hers, no questions
       - the same field, while Leo is typing: Leo is asked, and keeps his
       - she deletes it while Leo is typing: he puts it back with his change
     Leo's page gets Maya's changes live (Cycle 10), but not while he's
     typing: saving then still says what she changed meanwhile.
  3. Delete and Undo, through the store as the Calendar's buttons do.

The event is deleted at the end, so runs don't pile up.
"""

import os
import re
import sys
import time

from playwright.sync_api import Browser, Page, sync_playwright

from signout import sign_out_all

BASE = os.environ.get("BASE_URL", "http://web:8080")
PASSWORD = os.environ.get("DEMO_PASSWORD", "password")
VISIBLE = ":visible"
TITLE = f"Check: games night {int(time.time()) % 100000}"

results: list[bool] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({extra})" if extra and not ok else ""))


def sign_in(browser: Browser, username: str, errors: list[str]) -> Page:
    page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
    page.on("pageerror", lambda e: errors.append(f"{username}: {e}"))
    # Expected: 401 before signing in, the 409s of editing at the same time,
    # and 404s while this check asks for the event it deleted.
    page.on(
        "console",
        lambda m: m.type == "error"
        and not re.search(r"status of (401|404|409)", m.text)
        and errors.append(f"{username}: {m.text}"),
    )
    page.goto(f"{BASE}/index.html#signin")
    page.wait_for_selector(".auth")
    page.fill("input[autocomplete='username']", username)
    page.fill("input[aria-label='Password']", PASSWORD)
    page.click("form.auth__form button[type=submit]")
    page.wait_for_function("!document.body.classList.contains('is-signed-out')", timeout=10000)
    return page


def api(page: Page, path: str, method: str = "GET", body: object = None):
    return page.evaluate(
        """async ([path, method, body]) => {
            const r = await fetch('/api/v1' + path, {
                method, headers: { 'Content-Type': 'application/json' },
                body: body === null ? undefined : JSON.stringify(body) });
            return { status: r.status, json: r.status === 204 ? null : await r.json() };
        }""",
        [path, method, body],
    )


def server_event(page: Page, event_id: str) -> dict:
    return api(page, f"/events/{event_id}")["json"]


def wait_for(page: Page, test, timeout: float = 8.0):
    """Ask the server until `test(event)` holds (the browser sends in the background)."""
    deadline = time.monotonic() + timeout
    while True:
        value = test()
        if value or time.monotonic() > deadline:
            return value
        page.wait_for_timeout(200)


def open_event(page: Page, event_id: str) -> None:
    page.goto(f"{BASE}/index.html#event-{event_id}")
    page.reload()  # a fresh load, with the server's copy
    page.wait_for_selector(f".event-page__title{VISIBLE}", timeout=10000)


def start_renaming(page: Page, title: str) -> None:
    """Click the name and type a new one, but don't save it yet."""
    page.click(f".event-page__title{VISIBLE}")
    page.locator(f".event-page__title .in-place__input{VISIBLE}").fill(title)


def finish_renaming(page: Page) -> None:
    page.locator(f".event-page__title .in-place__input{VISIBLE}").press("Enter")


def rename_in_place(page: Page, title: str) -> None:
    start_renaming(page, title)
    finish_renaming(page)


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    event_id = None

    maya = sign_in(browser, "maya", errors)
    leo = sign_in(browser, "leo", errors)
    spaces = api(maya, "/me/spaces")["json"]
    juniper = next((s for s in spaces if s.get("slug") == "juniper"), None)
    if juniper is None:
        sys.exit("Maya isn't in 14 Juniper Lane: run `make seed` first.")

    try:
        # 1. Maya adds an event on the Calendar.
        # The group first (once it's copied from the server, its calendar opens).
        maya.goto(f"{BASE}/index.html#space-{juniper['id']}")
        maya.wait_for_selector(".module-frame[data-module-id$='--calendar']", timeout=10000)
        maya.goto(f"{BASE}/index.html#module-{juniper['id']}--calendar")
        maya.click(f"button[title^='New event']{VISIBLE}", timeout=10000)
        maya.fill(f".event-editor__title{VISIBLE}", TITLE)
        maya.click(f".event-editor button[type=submit]{VISIBLE}")

        def made():
            events = api(maya, f"/spaces/{juniper['id']}/events")["json"]
            return next((e for e in events if e["title"] == TITLE), None)

        event = wait_for(maya, made)
        check("Maya's new event is on the server", event is not None)
        if event is None:
            raise SystemExit
        event_id = event["id"]
        check("she hosts it", event["host"]["username"] == "maya", str(event["host"]))
        check(
            "and she's going",
            wait_for(maya, lambda: server_event(maya, event_id)["my_answer"] == "going"),
        )
        local_id = maya.evaluate(
            """(title) => import('/js/state/store.js').then(({ getSpaces }) =>
                getSpaces().flatMap((s) => s.modules).flatMap((m) => m.data?.events ?? [])
                    .find((e) => e.title === title)?.id)""",
            TITLE,
        )
        check("her browser has it by the server's id", local_id == event_id, str(local_id))

        open_event(leo, event_id)
        check("Leo sees it", leo.inner_text(f".event-page__title{VISIBLE}").strip() == TITLE)

        # 2a. Different fields: Maya the place, Leo the name.
        moved = api(
            maya, f"/events/{event_id}", "PATCH", {"version": 1, "location": "Maya’s kitchen"}
        )
        check("Maya changes the place", moved["status"] == 200, str(moved))
        rename_in_place(leo, f"{TITLE} (Leo)")
        both = wait_for(leo, lambda: server_event(leo, event_id)["title"] == f"{TITLE} (Leo)")
        now = server_event(leo, event_id)
        check(
            "Leo's new name goes on top of her place, without asking",
            bool(both) and now["location"] == "Maya’s kitchen",
            f"{now['title']} / {now['location']}",
        )
        check("no dialog for that", leo.locator(".event-conflict").count() == 0)

        # 2b. The same field, while Leo is typing.
        leo.wait_for_timeout(1500)  # Leo's page has his own last change
        start_renaming(leo, f"{TITLE} (Leo again)")
        renamed = api(
            maya, f"/events/{event_id}", "PATCH", {"version": now["version"], "title": f"{TITLE} (Maya)"}
        )
        check("Maya renames it too", renamed["status"] == 200, str(renamed))
        leo.wait_for_timeout(1500)  # her change arrives live, and waits for him
        check(
            "Leo's typing isn't swept away",
            leo.locator(f".event-page__title .in-place__input{VISIBLE}").count() == 1,
        )
        finish_renaming(leo)
        leo.wait_for_selector(".event-conflict", timeout=8000)
        dialog = leo.inner_text(".event-conflict")
        check("Leo is asked", "Maya changed this event while you were editing" in dialog, dialog)
        check(
            "with both names",
            f"{TITLE} (Maya)" in dialog and f"{TITLE} (Leo again)" in dialog,
            dialog,
        )
        leo.click(".event-conflict button:has-text('Use mine')")
        kept = wait_for(
            leo, lambda: server_event(leo, event_id)["title"] == f"{TITLE} (Leo again)"
        )
        check("Use mine keeps his", bool(kept), server_event(leo, event_id)["title"])

        # 2c. Maya deletes it while Leo is typing.
        leo.wait_for_timeout(1500)
        start_renaming(leo, f"{TITLE} (back)")
        gone = api(maya, f"/events/{event_id}", "DELETE")
        check("Maya deletes it", gone["status"] == 204, str(gone))
        leo.wait_for_timeout(1500)
        finish_renaming(leo)
        leo.wait_for_selector(".event-conflict", timeout=8000)
        dialog = leo.inner_text(".event-conflict")
        check("Leo is told", "Maya deleted this event" in dialog, dialog)
        leo.click(".event-conflict button:has-text('Put it back with my changes')")
        back = wait_for(
            leo,
            lambda: api(leo, f"/events/{event_id}")["json"].get("title") == f"{TITLE} (back)",
        )
        check("he puts it back, with his change", bool(back))

        # 3. Delete and Undo, through the store (as the Calendar's Delete and Undo do).
        maya.reload()
        maya.wait_for_timeout(1500)
        maya.evaluate(
            """async (id) => {
                const store = await import('/js/state/store.js');
                const { findEvent } = await import('/js/state/events.js');
                const found = findEvent(id);
                const module = store.getModule(found.moduleId);
                const before = structuredClone(module.data);
                store.updateModuleData(module.id, { ...before, events: before.events.filter((e) => e.id !== id) });
                window.__undo = () => store.updateModuleData(module.id, before);
            }""",
            event_id,
        )
        deleted = wait_for(maya, lambda: api(maya, f"/events/{event_id}")["status"] == 404)
        check("Delete deletes it on the server", bool(deleted))
        maya.evaluate("window.__undo()")
        undone = wait_for(maya, lambda: api(maya, f"/events/{event_id}")["status"] == 200)
        check("Undo brings it back", bool(undone))
    finally:
        if event_id:
            api(maya, f"/events/{event_id}", "DELETE")

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
