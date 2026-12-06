"""Browser check of an event's own page, for its host.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
Maya adds an event to 14 Juniper Lane, opens it from Coming up on her
Dashboard, and finds Edit and Delete at the top of its page. Edit changes
its name on the server; Delete removes it, and Undo puts it back. Owen, a
member who is invited but doesn't host it, sees neither button. (It's
invite-only: in this group, any member may edit an event the whole group
can see.) The event is deleted at the end.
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
TITLE = f"Page check {int(time.time())}"

results: list[bool] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({extra})" if extra and not ok else ""))


def sign_in(browser: Browser, username: str, errors: list[str]) -> Page:
    page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
    page.on("pageerror", lambda e: errors.append(f"{username}: {e}"))
    page.on(
        "console",
        lambda m: m.type == "error"
        and not re.search(r"status of (401|403|404)", m.text)
        and errors.append(f"{username}: {m.text}"),
    )
    page.goto(f"{BASE}/index.html#signin")
    page.wait_for_selector(".auth")
    page.fill("input[autocomplete='username']", username)
    page.fill("input[aria-label='Password']", PASSWORD)
    page.click("form.auth__form button[type=submit]")
    page.wait_for_function("!document.body.classList.contains('is-signed-out')", timeout=10000)
    page.wait_for_timeout(2600)  # "Welcome to 3den" on a first sign-in
    page.wait_for_load_state("networkidle")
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
    """The event as the server has it now (a deleted one answers 404)."""
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(500)
    return api(page, f"/events/{event_id}")


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    maya = sign_in(browser, "maya", errors)
    juniper = next((s for s in api(maya, "/me/spaces")["json"] if s.get("slug") == "juniper"), None)
    if juniper is None:
        sys.exit("Maya isn't in 14 Juniper Lane: run `make seed` first.")
    members = api(maya, f"/spaces/{juniper['id']}/members")["json"]
    owen = next(m["account"]["id"] for m in members if m["account"]["username"] == "owen")
    starts = time.strftime("%Y-%m-%dT18:00:00Z", time.gmtime(time.time() + 3 * 86400))
    made = api(
        maya,
        f"/spaces/{juniper['id']}/events",
        "POST",
        {
            "title": TITLE,
            "starts_at": starts,
            "time_zone": "America/Chicago",
            "visibility": "invite",
            "invitees": [owen],
        },
    )
    assert made["status"] == 201, made
    event_id = made["json"]["id"]

    try:
        # 1. From Coming up on the Dashboard, to the event's page.
        maya = sign_in(browser, "maya", errors)  # a fresh sign-in loads the new event
        link = maya.locator(f"a.dashboard__event-title:has-text('{TITLE}')").first
        link.wait_for(timeout=8000)
        link.click()
        maya.wait_for_url(re.compile(f"#event-{event_id}$"), timeout=8000)
        edit = maya.locator(f".event-page__edit{VISIBLE}")
        delete = maya.locator(f".event-page__delete{VISIBLE}")
        check("the host sees Edit at the top", edit.count() == 1)
        check("and Delete", delete.count() == 1)

        # 2. Edit: the calendar's editor, and the new name reaches the server.
        edit.click()
        name = maya.locator(f"form.event-editor input[aria-label='Name']{VISIBLE}")
        name.wait_for(timeout=5000)
        name.fill(f"{TITLE} (edited)")
        maya.locator(f"form.event-editor button[type=submit]{VISIBLE}").click()
        maya.wait_for_selector(f"h1:has-text('{TITLE} (edited)')", timeout=5000)
        saved = server_event(maya, event_id)
        check("Edit saves the new name on the server", saved["json"]["title"] == f"{TITLE} (edited)")

        # 3. Delete, then Undo.
        maya.locator(f".event-page__delete{VISIBLE}").click()
        maya.wait_for_selector(".toast:has-text('Deleted')", timeout=5000)
        check("Delete leaves the page", not maya.url.endswith(f"#event-{event_id}"), maya.url)
        check("and the server deletes it", server_event(maya, event_id)["status"] == 404)
        maya.locator(".toast button:has-text('Undo')").click()
        check("Undo puts it back", server_event(maya, event_id)["status"] == 200)

        # 4. Owen is invited but doesn't host it: no Edit or Delete.
        guest = sign_in(browser, "owen", errors)
        guest.goto(f"{BASE}/index.html#event-{event_id}")
        guest.wait_for_selector("h1.event-page__title", timeout=8000)
        check(
            "a guest sees neither button",
            guest.locator(f".event-page__edit{VISIBLE}").count() == 0
            and guest.locator(f".event-page__delete{VISIBLE}").count() == 0,
        )
    finally:
        api(maya, f"/events/{event_id}", "DELETE")

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
