"""Browser check of notifications (Cycle 9).

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
Maya adds an event to 14 Juniper Lane. Leo's bell shows it (once his page
checks, as it does every minute and when he comes back to the tab), and
clicking it opens the event and marks it read. Leo's email for it is in
Mailpit, the Mac's mail catcher. Leo mutes the group, and
Maya's next event doesn't reach his bell. Account settings shows the
server's email setting. The events are deleted at the end.
"""

import json
import os
import re
import sys
import time
import urllib.request

from playwright.sync_api import Browser, Page, sync_playwright

from signout import sign_out_all

BASE = os.environ.get("BASE_URL", "http://web:8080")
MAILPIT = os.environ.get("MAILPIT_URL", "http://mailpit:8025")
PASSWORD = os.environ.get("DEMO_PASSWORD", "password")
VISIBLE = ":visible"
TITLE = f"Bell check {int(time.time())}"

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


def come_back_to_the_tab(page: Page) -> None:
    """What the page does when you return to its tab: check the bell straight away."""
    page.evaluate("document.dispatchEvent(new Event('visibilitychange'))")
    page.wait_for_load_state("networkidle")


def new_event(page: Page, space_id: str, title: str) -> str:
    starts = time.strftime("%Y-%m-%dT18:00:00Z", time.gmtime(time.time() + 5 * 86400))
    made = api(
        page,
        f"/spaces/{space_id}/events",
        "POST",
        {"title": title, "starts_at": starts, "time_zone": "America/Chicago"},
    )
    assert made["status"] == 201, made
    return made["json"]["id"]


def mailpit_email(subject_part: str, to: str, timeout: float = 10.0) -> dict | None:
    """The newest email in Mailpit to this address whose subject has this in
    it (the worker sends within a second or two). Everyone in the group gets
    one, so the address matters."""
    end = time.time() + timeout
    while time.time() < end:
        with urllib.request.urlopen(f"{MAILPIT}/api/v1/messages?limit=50") as answer:
            for message in json.load(answer)["messages"]:
                addresses = [person["Address"] for person in message["To"]]
                if subject_part in message["Subject"] and to in addresses:
                    return message
        time.sleep(0.5)
    return None


def bell_lines(page: Page) -> list[str]:
    return [t.strip() for t in page.locator(f".notifications-menu__text{VISIBLE}").all_inner_texts()]


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    made: list[str] = []

    maya = sign_in(browser, "maya", errors)
    leo = sign_in(browser, "leo", errors)
    juniper = next((s for s in api(maya, "/me/spaces")["json"] if s.get("slug") == "juniper"), None)
    if juniper is None:
        sys.exit("Maya isn't in 14 Juniper Lane: run `make seed` first.")
    api(leo, "/me/notifications/read-all", "POST")  # start from nothing unread
    leo.reload()
    leo.wait_for_load_state("networkidle")

    try:
        # 1. Maya adds an event; Leo's bell shows it.
        made.append(new_event(maya, juniper["id"], TITLE))
        come_back_to_the_tab(leo)
        badge = leo.locator(f".app-bar__bell-count{VISIBLE}")
        try:
            badge.wait_for(timeout=8000)
            count = badge.inner_text()
        except Exception:
            count = ""
        check("Leo's bell shows one unread", count == "1", count)

        leo.click(f".app-bar__bell{VISIBLE}")
        leo.wait_for_selector(f".notifications-menu__text:has-text('{TITLE}'){VISIBLE}", timeout=8000)
        first = bell_lines(leo)[0]
        check(
            "the newest line is Maya's event",
            first.startswith(f"Maya") and f"added “{TITLE}” to 14 Juniper Lane" in first,
            first,
        )
        leo.locator(f".notifications-menu__item{VISIBLE}").first.click()
        leo.wait_for_url(re.compile(f"#event-{made[0]}$"), timeout=8000)
        check("clicking it opens the event", True)
        unread = api(leo, "/me/notifications/unread-count")["json"]["count"]
        check("and marks it read", unread == 0, str(unread))
        leo.wait_for_timeout(500)
        check("the bell's count goes", leo.locator(f".app-bar__bell-count{VISIBLE}").count() == 0)

        # Leo's email, caught by Mailpit.
        leo_address = api(leo, "/me")["json"]["email"]
        email = mailpit_email(f"“{TITLE}”", leo_address)
        check("Leo's email is in Mailpit", email is not None, leo_address)
        if email:
            with urllib.request.urlopen(f"{MAILPIT}/api/v1/message/{email['ID']}") as answer:
                body = json.load(answer)["Text"]
            check("with a link to the event", f"#event-{made[0]}" in body, body[:200])

        # 2. Leo mutes the group: Maya's next event doesn't reach him.
        leo.goto(f"{BASE}/index.html#space-{juniper['id']}")
        leo.wait_for_selector(".module-frame[data-module-id$='--calendar']", timeout=10000)
        leo.click(f".space-header__mute{VISIBLE}")
        leo.wait_for_selector(f".space-header__mute.is-muted{VISIBLE}", timeout=8000)
        mine = next(s for s in api(leo, "/me/spaces")["json"] if s["id"] == juniper["id"])
        check("muting saves on the server", mine["muted"] is True, str(mine.get("muted")))
        made.append(new_event(maya, juniper["id"], f"{TITLE} (muted)"))
        lines = api(leo, "/me/notifications")["json"]["lines"]
        check(
            "a muted group's new event doesn't reach the bell",
            not any("(muted)" in line["text"] for line in lines),
        )
        leo.click(f".space-header__mute.is-muted{VISIBLE}")
        leo.wait_for_selector(f".space-header__mute:not(.is-muted){VISIBLE}", timeout=8000)
        mine = next(s for s in api(leo, "/me/spaces")["json"] if s["id"] == juniper["id"])
        check("and unmuting too", mine["muted"] is False)

        # 3. Account settings: the server's email setting.
        leo.goto(f"{BASE}/index.html#account-notifications")
        leo.wait_for_selector("input[name='email'][value='on']", state="attached", timeout=8000)
        leo.wait_for_timeout(300)
        on = leo.locator("input[name='email']").first.is_checked()
        check("Account settings shows email as it happens", on)
        leo.locator("label.settings-choice:has-text('No emails')").click()
        leo.wait_for_timeout(800)
        saved = api(leo, "/me/notification-settings")["json"]
        check("choosing No emails saves it", saved["email"] == "off", str(saved))
        api(leo, "/me/notification-settings", "PATCH", {"email": "on"})
    finally:
        for event_id in made:
            api(maya, f"/events/{event_id}", "DELETE")
        api(leo, "/me/notifications/read-all", "POST")

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
