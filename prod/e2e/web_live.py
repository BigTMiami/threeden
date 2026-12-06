"""Browser check of live updates (Cycle 10): two people, two windows, no reloads.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
Maya and Leo each have 3den open. Maya adds an event and opens its page.
- Leo answers Going (as if on his phone), and Maya's page shows it.
- Maya renames it, and Leo's open page shows the new name.
- Maya adds another event, and Leo's bell goes up.
- Maya deletes the first one, and Leo's page says it's gone.
- Leo signs out his first window from a second one, and the first one
  signs out too.
No one reloads; nothing waits for a timer. The events are deleted at the end.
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
TITLE = f"Live check {int(time.time())}"
QUICK = 5000  # ms: live changes show within a second or two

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


def shows(page: Page, selector: str) -> bool:
    try:
        page.wait_for_selector(selector, timeout=QUICK)
        return True
    except Exception:
        return False


def new_event(page: Page, space_id: str, title: str) -> str:
    starts = time.strftime("%Y-%m-%dT18:00:00Z", time.gmtime(time.time() + 4 * 86400))
    made = api(
        page,
        f"/spaces/{space_id}/events",
        "POST",
        {"title": title, "starts_at": starts, "time_zone": "America/Chicago"},
    )
    assert made["status"] == 201, made
    return made["json"]["id"]


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    made: list[str] = []

    maya = sign_in(browser, "maya", errors)
    leo = sign_in(browser, "leo", errors)
    juniper = next((s for s in api(maya, "/me/spaces")["json"] if s.get("slug") == "juniper"), None)
    if juniper is None:
        sys.exit("Maya isn't in 14 Juniper Lane: run `make seed` first.")
    api(leo, "/me/notifications/read-all", "POST")
    leo.wait_for_timeout(1000)

    try:
        # Maya adds an event; both open its page. (Leo's arrives live.)
        made.append(new_event(maya, juniper["id"], TITLE))
        event_id = made[0]
        leo.goto(f"{BASE}/index.html#event-{event_id}")
        check("Leo's page has the new event without a reload", shows(leo, f"h1:has-text('{TITLE}')"))
        maya.goto(f"{BASE}/index.html#event-{event_id}")
        maya.wait_for_selector(f"h1:has-text('{TITLE}')", timeout=8000)

        # 1. Leo answers Going, as if on his phone: Maya's page shows it.
        answered = api(leo, f"/events/{event_id}/rsvp", "PUT", {"answer": "going"})
        assert answered["status"] == 200, answered
        check(
            "Leo's Going shows on Maya's open page",
            shows(maya, f".rsvp__button--going:has-text('Going · 1'){VISIBLE}"),
        )

        # 2. Maya renames it: Leo's open page shows the new name.
        version = api(maya, f"/events/{event_id}")["json"]["version"]
        renamed = api(maya, f"/events/{event_id}", "PATCH", {"version": version, "title": f"{TITLE}!"})
        assert renamed["status"] == 200, renamed
        check("Maya's new name shows on Leo's page", shows(leo, f"h1:has-text('{TITLE}!')"))

        # 3. Another event: Leo's bell goes up.
        made.append(new_event(maya, juniper["id"], f"{TITLE} (two)"))
        check(
            "Leo's bell counts it at once",
            shows(leo, f".app-bar__bell-count{VISIBLE}"),
        )

        # 4. Maya deletes the first: Leo's page says it's gone.
        api(maya, f"/events/{event_id}", "DELETE")
        made.remove(event_id)
        check("a deleted event leaves Leo's page", shows(leo, "text=This event doesn’t exist"))

        # 5. Leo signs out his first window from a second one.
        leo_again = sign_in(browser, "leo", errors)
        sessions = api(leo_again, "/me/sessions")["json"]
        others = [s for s in sessions if not s.get("current")]
        for session in others:
            api(leo_again, f"/me/sessions/{session['id']}", "DELETE")
        check(
            "the signed-out window signs out too",
            shows(leo, ".auth"),
            f"{len(others)} other sign-ins",
        )
    finally:
        for event_id in made:
            api(maya, f"/events/{event_id}", "DELETE")

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
