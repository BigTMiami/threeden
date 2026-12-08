"""Browser check of Messages and a group's Chat on the server (Cycle 14), in two windows.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
A Chat is put on 14 Juniper Lane's page first.
- Leo has Messages open. Maya writes in the Chat card on Juniper's page.
  The server has it, and Leo's list shows the chat as unread, with no
  reload. He opens it (now read on the server) and reacts with 👍.
- Leo starts a direct message to Maya from New message. Maya's open
  Messages shows it with no reload. She replies, quoting it, and Leo's open
  conversation shows her reply, with the quote.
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
CHAT = f"mod-chat-{STAMP}"
HELLO = f"Who’s around Saturday? ({STAMP})"
DIRECT = f"Are you coming to the meeting? ({STAMP})"
REPLY = f"Yes, at 7 ({STAMP})"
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


def message(page: Page, text: str) -> str:
    return f"article.message:has(.message__body:has-text('{text}'))"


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
    leo_id = api(leo, "/me")["json"]["id"]

    def chat() -> dict:
        return api(maya, f"/spaces/{space_id}/chats/{CHAT}")["json"]

    def in_list(who: Page, conversation_id: str) -> dict | None:
        found = api(who, "/conversations")["json"]["conversations"]
        return next((c for c in found if c["id"] == conversation_id), None)

    def direct_with_leo() -> dict | None:
        found = api(maya, "/conversations")["json"]["conversations"]
        return next(
            (c for c in found if c["kind"] == "direct" and any(p["id"] == leo_id for p in c["people"])),
            None,
        )

    try:
        # A Chat on Juniper's page (as the website's editor would add it).
        sent = as_sent(original)
        sent["modules"].append({"id": CHAT, "type": "chat", "title": "Chat", "span": 6, "rows": 13, "tab": "home", "list_id": None})
        added = api(maya, page_path, "PUT", {"version": original["version"], **sent})
        assert added["status"] == 200, added
        card = f"[data-module-id='{CHAT}']"

        # 1. Leo has Messages open; Maya writes in the Chat card.
        leo.goto(f"{BASE}/index.html#messages")
        leo.wait_for_load_state("networkidle")
        maya.goto(f"{BASE}/index.html#space-{space_id}")
        maya.wait_for_load_state("networkidle")
        box = f"{card} textarea[aria-label='Message']"
        check("the Chat shows on Juniper's page, ready to write in", shows(maya, f"{box}{VISIBLE}"))
        maya.fill(box, HELLO)
        maya.press(box, "Enter")
        said = wait_for(lambda: any(m["body"] == HELLO for m in chat()["messages"]))
        check("the server has Maya's message in the group's chat", bool(said))
        chat_id = chat()["id"]

        # 2. Leo's open list shows the chat as unread; he opens it and reacts.
        row = f".conversation-row[href='#messages-{chat_id}']"
        check("Leo's Messages shows the chat as unread, with no reload", shows(leo, f"{row} .unread-badge"))
        leo.click(row)
        hello = message(leo, HELLO)
        check("Leo sees Maya's message", shows(leo, f"{hello}{VISIBLE}"))
        read = wait_for(lambda: (c := in_list(leo, chat_id)) and c["unread"] == 0)
        check("opening it marks it read on the server", bool(read))
        leo.hover(hello)
        leo.click(f"{hello} button[aria-label='React with 👍']")
        reacted = wait_for(
            lambda: any(
                m["body"] == HELLO and any(r["emoji"] == "👍" and leo_id in r["people"] for r in m["reactions"])
                for m in chat()["messages"]
            )
        )
        check("the server has Leo's 👍", bool(reacted))

        # 3. Maya opens Messages; Leo starts a direct message to her.
        maya.goto(f"{BASE}/index.html#messages")
        maya.wait_for_load_state("networkidle")
        leo.goto(f"{BASE}/index.html#messages-new")
        leo.fill("input[aria-label='To']", "maya")
        leo.click(".people-search__option:has-text('@maya')")
        leo.click("form.new-conversation button[type=submit]")
        leo.wait_for_function("/^#messages-[0-9a-f-]{36}$/.test(location.hash)", timeout=QUICK)
        leo_box = f".messages-page__main textarea[aria-label='Message']{VISIBLE}"
        leo.fill(leo_box, DIRECT)
        leo.press(leo_box, "Enter")
        direct = wait_for(lambda: (c := direct_with_leo()) and c["last_message"] and c["last_message"]["body"] == DIRECT and c)
        check("the server has Leo's direct message", bool(direct))

        # 4. Maya's open Messages shows it; she replies, quoting it.
        direct_row = f".conversation-row[href='#messages-{direct['id'] if direct else 'none'}']"
        check("Maya's Messages shows Leo's message, with no reload", shows(maya, f"{direct_row} .unread-badge"))
        maya.click(direct_row)
        question = message(maya, DIRECT)
        check("Maya sees it", shows(maya, f"{question}{VISIBLE}"))
        maya.hover(question)
        maya.click(f"{question} button[aria-label='Reply']")
        maya_box = f".messages-page__main textarea[aria-label='Message']{VISIBLE}"
        maya.fill(maya_box, REPLY)
        maya.press(maya_box, "Enter")
        replied = wait_for(
            lambda: (c := direct_with_leo())
            and c["last_message"]
            and c["last_message"]["body"] == REPLY
            and (c["last_message"]["reply_to"] or {}).get("body") == DIRECT
        )
        check("the server has Maya's reply, quoting Leo", bool(replied))

        # 5. Leo's open conversation shows her reply, with the quote.
        answer = message(leo, REPLY)
        check("Leo's open conversation shows Maya's reply, with no reload", shows(leo, f"{answer}{VISIBLE}"))
        check("with the quote of his message", shows(leo, f"{answer} .message__quote:has-text('{STAMP}')"))
    finally:
        now = api(maya, page_path)["json"]
        put = api(maya, page_path, "PUT", {"version": now["version"], **as_sent(original)})
        check("Juniper's page is put back", put["status"] == 200, str(put["status"]))

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
