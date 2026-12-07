"""Browser check of a group's page on the server (Cycle 12), in two windows.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
Maya and Leo both have 14 Juniper Lane open.
- Maya edits the page: she adds a Document and writes in it. The server has
  both, and Leo's open page shows them with no reload, with a note that
  Maya added it.
- She adds a Tasks module. It becomes a list, and the page on the server
  has it.
- She adds a tab called "House". Leo's page shows the new tab.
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
WORDS = f"Quiet hours start at 10 ({STAMP})"
TAB = f"House {STAMP}"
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
    """A page from the server, as it's sent back."""
    keys = ("id", "type", "title", "span", "rows", "tab", "list_id")
    return {
        "tabs": page["tabs"],
        "cover": page["cover"],
        "modules": [{k: m[k] for k in keys} for m in page["modules"]],
    }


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
    original = api(maya, page_path)["json"]
    known = {m["id"] for m in original["modules"]}
    list_id = None

    def server_page() -> dict:
        return api(maya, page_path)["json"]

    def added(kind: str):
        return next((m for m in server_page()["modules"] if m["type"] == kind and m["id"] not in known), None)

    try:
        for page in (maya, leo):
            page.goto(f"{BASE}/index.html#space-{space_id}")
            page.wait_for_load_state("networkidle")
        check(
            "the old 'stays in this browser' note is gone",
            maya.locator("text=stays in this browser").count() == 0,
        )

        # 1. Maya turns on editing and adds a Document. Leo is told.
        maya.click(".friend-menu button:has-text('Edit')")
        maya.click(".post-menu__item:has-text('Edit this page')")
        maya.click(f".library-item:has-text('Document'){VISIBLE}")
        doc = wait_for(lambda: added("note"))
        check("the server's page has the new Document", doc is not None)
        doc_card = f"[data-module-id='{doc['id'] if doc else 'none'}']"
        check("Leo is told Maya added it", shows(leo, f".toast:has-text('Maya added'){VISIBLE}"))

        # 2. She writes in it; the server has the words.
        maya.click(f"{doc_card} .rich-text__content")
        maya.keyboard.type(WORDS)
        saved = wait_for(lambda: (d := added("note")) and WORDS in d["document"]["html"])
        check("the server has what she wrote", bool(saved))

        # 3. Leo's open page shows it.
        check("Leo's page shows the Document and its words", shows(leo, f"{doc_card}:has-text('{WORDS}')"))

        # 4. A Tasks module becomes a list, and the page has it.
        maya.click(f".library-item:has-text('Tasks'){VISIBLE}")
        tasks = wait_for(lambda: added("todo"))
        list_id = tasks["list_id"] if tasks else None
        lists = api(maya, f"/spaces/{space_id}/task-lists")["json"]
        check(
            "a Tasks module is on the server's page, with its own list",
            bool(list_id) and any(entry["id"] == list_id for entry in lists),
        )

        # 5. A tab called House; Leo's page shows it.
        maya.click(".space-tabs button:has-text('Add tab')")
        maya.fill(".space-tabs__rename", TAB)
        maya.keyboard.press("Enter")
        has_tab = wait_for(lambda: TAB in [t["name"] for t in server_page()["tabs"]])
        check("the server's page has the House tab", bool(has_tab))
        check("Leo's page shows the House tab", shows(leo, f".space-tabs__tab:has-text('{TAB}')"))
        maya.click(".space-header__done")
    finally:
        # Put Juniper's page back as it was.
        now = server_page()
        put = api(maya, page_path, "PUT", {"version": now["version"], **as_sent(original)})
        check("Juniper's page is put back", put["status"] == 200, str(put["status"]))
        if list_id:
            api(maya, f"/task-lists/{list_id}", "DELETE")

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
