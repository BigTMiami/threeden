"""Browser check of a group's Forum on the server (Cycle 13), in two windows.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
A Forum is put on 14 Juniper Lane's page first.
- Leo starts a thread on the Forum's page. The server has it.
- Maya opens it and follows it. The server has that.
- Leo replies. The server has the reply, Maya's bell says Leo replied, and
  Maya's open thread shows the reply with no reload.
Juniper's page is put back as it was at the end.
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
STAMP = int(time.time())
TITLE = f"Paint colors for the porch? ({STAMP})"
REPLY = f"Blue, like the door ({STAMP})"
FORUM = f"mod-forum-{STAMP}"
QUICK = 8000  # ms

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


def shows(page: Page, selector: str, timeout: int = QUICK) -> bool:
    try:
        page.wait_for_selector(selector, timeout=timeout)
        return True
    except Exception:
        return False


def wait_for(fn, timeout: float = QUICK / 1000):
    """fn() until it's truthy (the server's answer can take a moment)."""
    end = time.time() + timeout
    while True:
        value = fn()
        if value or time.time() > end:
            return value
        time.sleep(0.3)


def as_sent(page: dict) -> dict:
    keys = ("id", "type", "title", "span", "rows", "tab", "list_id")
    return {"tabs": page["tabs"], "cover": page["cover"], "modules": [{k: m[k] for k in keys} for m in page["modules"]]}


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    maya = sign_in(browser, "maya", errors)
    leo = sign_in(browser, "leo", errors)
    juniper = next((s for s in api(maya, "/me/spaces")["json"] if s.get("slug") == "juniper"), None)
    if juniper is None:
        sys.exit("Maya isn't in 14 Juniper Lane: run `make seed` first.")
    space_id = juniper["id"]
    page_path = f"/spaces/{space_id}/page"
    forum_path = f"/spaces/{space_id}/forums/{FORUM}"
    original = api(maya, page_path)["json"]
    api(maya, "/me/notifications/read-all", "POST")

    def server_thread(who: Page = maya) -> dict | None:
        found = api(who, forum_path)["json"]
        return next((t for t in found.get("threads", []) if t["title"] == TITLE), None)

    try:
        # A Forum on Juniper's page (as the website's editor would add it).
        sent = as_sent(original)
        sent["modules"].append({"id": FORUM, "type": "forum", "title": "Forum", "span": 6, "rows": 12, "tab": "home", "list_id": None})
        added = api(maya, page_path, "PUT", {"version": original["version"], **sent})
        assert added["status"] == 200, added

        # 1. Leo starts a thread on the Forum's page (once his page has the Forum).
        for page in (leo, maya):
            page.goto(f"{BASE}/index.html#space-{space_id}")
            page.wait_for_load_state("networkidle")
            shows(page, f"[data-module-id='{FORUM}']{VISIBLE}")
        leo.goto(f"{BASE}/index.html#module-{FORUM}")
        leo.wait_for_load_state("networkidle")
        check("the Forum's page opens", shows(leo, f".forum-page__new{VISIBLE}"))
        leo.click(f".forum-page__new{VISIBLE}")
        leo.fill(f"input[aria-label='Thread title']{VISIBLE}", TITLE)
        leo.fill(f"textarea[aria-label='Thread text']{VISIBLE}", "For the porch. Ideas?")
        leo.click(f"form:has(input[aria-label='Thread title']{VISIBLE}) button[type=submit]{VISIBLE}")
        thread = wait_for(server_thread)
        check("the server has Leo's thread", thread is not None)

        # 2. Maya opens it and follows it.
        maya.goto(f"{BASE}/index.html#module-{FORUM}")
        maya.wait_for_load_state("networkidle")
        maya.click(f".forum-thread__title:has-text('{TITLE}'){VISIBLE}")
        maya.click(f".forum__follow{VISIBLE}")
        following = wait_for(lambda: (t := server_thread()) and t["following"])
        check("the server has Maya following it", bool(following))

        # 3. Leo replies (his thread is open since he started it).
        box = f"textarea[aria-label='Write a reply']{VISIBLE}"
        if not shows(leo, box, timeout=3000):
            leo.click(f".forum-thread__title:has-text('{TITLE}'){VISIBLE}")
        leo.fill(box, REPLY)
        leo.click(f"form:has({box.replace(VISIBLE, '')}) button[type=submit]")
        replied = wait_for(lambda: (t := server_thread()) and any(r["body"] == REPLY for r in t["replies"]))
        check("the server has Leo's reply", bool(replied))
        check(
            "Maya's open thread shows it, with no reload",
            shows(maya, f".forum-post__body:has-text('{REPLY}'){VISIBLE}"),
        )
        lines = api(maya, "/me/notifications")["json"]["lines"]
        check("Maya is told Leo replied", any(line["kind"] == "forum_reply" and str(STAMP) in line["text"] for line in lines))
    finally:
        now = api(maya, page_path)["json"]
        put = api(maya, page_path, "PUT", {"version": now["version"], **as_sent(original)})
        check("Juniper's page is put back", put["status"] == 200, str(put["status"]))

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
