"""Browser check of a group's Board on the server (Cycle 13), in two windows.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
A Board is put on 14 Juniper Lane's page first.
- Maya posts "Rent is due Friday" from the Board's card, pinned for a week.
  The server has it, pinned.
- Leo's bell says Maya posted. He opens the Board, comments and likes it.
  The server has both, and Maya's open Board shows his comment with no
  reload.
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
POST = f"Rent is due Friday ({STAMP})"
COMMENT = f"I’ll pay Thursday ({STAMP})"
BOARD = f"mod-board-{STAMP}"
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
    board_path = f"/spaces/{space_id}/boards/{BOARD}"
    original = api(maya, page_path)["json"]
    api(leo, "/me/notifications/read-all", "POST")
    leo_id = api(leo, "/me")["json"]["id"]

    def server_post() -> dict | None:
        found = api(maya, board_path)["json"]
        return next((p for p in found.get("posts", []) if POST in p["body"]), None)

    try:
        # A Board on Juniper's page (as the website's editor would add it).
        sent = as_sent(original)
        sent["modules"].append({"id": BOARD, "type": "announcements", "title": "Board", "span": 6, "rows": 12, "tab": "home", "list_id": None})
        added = api(maya, page_path, "PUT", {"version": original["version"], **sent})
        assert added["status"] == 200, added
        card = f"[data-module-id='{BOARD}']"

        # 1. Maya posts from the card, pinned for a week.
        maya.goto(f"{BASE}/index.html#space-{space_id}")
        maya.wait_for_load_state("networkidle")
        check("the Board shows on Juniper's page", shows(maya, f"{card}{VISIBLE}"))
        maya.click(f"{card} .compose-toggle__open")
        maya.fill(f"{card} textarea[aria-label='Post']", POST)
        maya.select_option(f"{card} select[aria-label='Pin it']", "1w")
        maya.click(f"{card} .board-composer button[type=submit]")
        post = wait_for(server_post)
        check("the server has Maya's post", post is not None)
        check("pinned, for a week", bool(post and post["pinned"] and post["pin_until"]), str(post and post["pin_until"]))

        # 2. Leo's bell says Maya posted.
        leo.goto(f"{BASE}/index.html#space-{space_id}")
        leo.wait_for_load_state("networkidle")
        leo.click(".app-bar__bell")
        line = f".notifications-menu li:has-text('posted'):has-text('{STAMP}')"
        check("Leo's bell says Maya posted", shows(leo, f"{line}{VISIBLE}"))
        leo.keyboard.press("Escape")

        # 3. Maya has the Board open; Leo comments and likes it.
        maya.goto(f"{BASE}/index.html#module-{BOARD}")
        maya.wait_for_load_state("networkidle")
        leo.goto(f"{BASE}/index.html#module-{BOARD}")
        leo.wait_for_load_state("networkidle")
        comment_box = f"input[aria-label^='Comment on']{VISIBLE}"
        check("Leo sees the post on the Board's page", shows(leo, comment_box))
        leo.fill(comment_box, COMMENT)
        leo.keyboard.press("Enter")
        commented = wait_for(lambda: (p := server_post()) and any(c["body"] == COMMENT for c in p["comments"]))
        check("the server has Leo's comment", bool(commented))
        leo.locator(f".board-like{VISIBLE}").first.click()
        liked = wait_for(lambda: (p := server_post()) and leo_id in p["liked_by"])
        check("the server has Leo's like", bool(liked))
        check(
            "Maya's open Board shows Leo's comment, with no reload",
            shows(maya, f".announcement-comment__body:has-text('{COMMENT}')"),
        )
    finally:
        now = api(maya, page_path)["json"]
        put = api(maya, page_path, "PUT", {"version": now["version"], **as_sent(original)})
        check("Juniper's page is put back", put["status"] == 200, str(put["status"]))

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
