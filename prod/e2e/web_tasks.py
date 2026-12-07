"""Browser check of tasks on the server (Cycle 11), in two windows.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
Maya and Leo each have 3den open.
- Maya makes a list in 14 Juniper Lane; it shows on her page.
- She adds "Fix the porch light" from the list's card, for Leo, due in three
  days. The server has it, with Leo asked.
- Leo's bell says Maya asked him; he says yes with ✓.
- Leo ticks it off on the group's page, and Maya's open page shows it done,
  with no reload.
- Leo adds a task to his own list ("My tasks"), and the server has it.
The list (and Leo's task) are deleted at the end.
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
LIST = f"Chores {STAMP}"
TASK = f"Fix the porch light {STAMP}"
MINE = f"Call the dentist {STAMP}"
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


def server_task(page: Page, space_id: str, text: str) -> dict | None:
    for task_list in api(page, f"/spaces/{space_id}/task-lists")["json"]:
        for task in task_list["tasks"]:
            if task["text"] == text:
                return task
    return None


def wait_for(fn, timeout: float = QUICK / 1000):
    """fn() until it's truthy (the server's answer can take a moment)."""
    end = time.time() + timeout
    while True:
        value = fn()
        if value or time.time() > end:
            return value
        time.sleep(0.3)


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    list_id = None
    mine_id = None

    maya = sign_in(browser, "maya", errors)
    leo = sign_in(browser, "leo", errors)
    juniper = next((s for s in api(maya, "/me/spaces")["json"] if s.get("slug") == "juniper"), None)
    if juniper is None:
        sys.exit("Maya isn't in 14 Juniper Lane: run `make seed` first.")
    space_id = juniper["id"]
    api(leo, "/me/notifications/read-all", "POST")
    leo_id = api(leo, "/me")["json"]["id"]

    try:
        # 1. Maya makes a list (as her phone would); it shows on her open page.
        maya.goto(f"{BASE}/index.html#space-{space_id}")
        maya.wait_for_load_state("networkidle")
        made = api(maya, f"/spaces/{space_id}/task-lists", "POST", {"name": LIST})
        assert made["status"] == 201, made
        list_id = made["json"]["id"]
        card = f"[data-module-id='tasks-{list_id}']"
        check("the new list shows on Juniper's page, live", shows(maya, f"{card}{VISIBLE}"))

        # 2. She adds a task from the card: for Leo, due in three days.
        due = time.strftime("%Y-%m-%d", time.localtime(time.time() + 3 * 86400))
        maya.fill(f"{card} input[aria-label='New task']", TASK)
        maya.click(f"{card} button.member-picker")
        maya.click(".member-popover__option:has-text('Leo')")
        maya.keyboard.press("Escape")
        maya.fill(f"{card} input[aria-label='Due date']", due)
        maya.click(f"{card} .todo__form button[type=submit]")
        task = wait_for(lambda: server_task(maya, space_id, TASK))
        check("the server has Maya's task", task is not None)
        asked = task and [(a["account"]["id"], a["accepted"]) for a in task["assignees"]]
        check("with Leo asked, and its due date", asked == [(leo_id, False)] and task["due"] == due, str(asked))

        # 3. Leo's bell: Maya asked him. He says yes with ✓.
        leo.goto(f"{BASE}/index.html#space-{space_id}")
        leo.wait_for_load_state("networkidle")
        check("Leo's bell counts it", shows(leo, f".app-bar__bell-count{VISIBLE}"))
        leo.click(".app-bar__bell")
        line = f".notifications-menu li:has-text('asked you to do “{TASK}”')"
        check("the bell says Maya asked him", shows(leo, f"{line}{VISIBLE}"))
        leo.click(f"{line} .notifications-menu__accept")
        accepted = wait_for(
            lambda: (t := server_task(leo, space_id, TASK)) and t["assignees"][0]["accepted"]
        )
        check("✓ says yes on the server", bool(accepted))
        leo.keyboard.press("Escape")

        # 4. Leo ticks it off on the group's page; Maya's open page shows it.
        leo_card = f"[data-module-id='tasks-{list_id}']"
        leo.wait_for_selector(f"{leo_card} li:has-text('{TASK}')", timeout=QUICK)
        leo.click(f"{leo_card} li:has-text('{TASK}') .todo-item__check")
        done = wait_for(lambda: (t := server_task(leo, space_id, TASK)) and t["done"])
        check("ticking it off is saved on the server", bool(done))
        check(
            "Maya's open page shows it done, with no reload",
            shows(maya, f"{card} .todo__progress-label:has-text('1 of 1 done')"),
        )

        # 5. Leo's own list: a task added on his page reaches the server.
        own = api(leo, "/me/task-list")["json"]
        leo.goto(f"{BASE}/index.html#module-tasks-{own['id']}")
        check("his own list opens", shows(leo, f"input[aria-label='New task']{VISIBLE}"))
        leo.fill(f"input[aria-label='New task']{VISIBLE}", MINE)
        leo.keyboard.press("Enter")
        found = wait_for(
            lambda: next(
                (t for t in api(leo, "/me/task-list")["json"]["tasks"] if t["text"] == MINE), None
            )
        )
        mine_id = found["id"] if found else None
        check("the server has it on his own list", found is not None)
    finally:
        if list_id:
            api(maya, f"/task-lists/{list_id}", "DELETE")
        if mine_id:
            api(leo, f"/tasks/{mine_id}", "DELETE")

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
