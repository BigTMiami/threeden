"""Browser check of group chats on Home (Cycle 16): the Dashboard's Group chats.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
A Chat is put on 14 Juniper Lane's page first.
- Leo has his homepage open. Maya writes in Juniper's chat, and Leo's
  Dashboard shows her message, unread, with the group's name, and no reload.
- Leo replies from Home: the server has the reply in Juniper's chat, quoting
  her message, and the chat is no longer unread for him.
- On the full Dashboard, Leo hides Juniper's chat from Home (Choose groups),
  and its messages go; he shows it again, and they're back.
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
EARLIER = f"Keys are under the mat ({STAMP})"
HELLO = f"Who’s around Saturday? ({STAMP})"
REPLY = f"Me, after 10 ({STAMP})"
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



def row(text: str) -> str:
    return f".dashboard__row--chat:has(.dashboard__chat-body:has-text('{text}'))"


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    maya = sign_in(browser, "maya", errors)
    juniper = next((s for s in api(maya, "/me/spaces")["json"] if s.get("slug") == "juniper"), None)
    if juniper is None:
        sys.exit("Maya isn't in 14 Juniper Lane: run `make seed` first.")
    space_id = juniper["id"]
    page_path = f"/spaces/{space_id}/page"
    original = api(maya, page_path)["json"]
    chat_id = None

    try:
        # A Chat on Juniper's page (as the website's editor would add it), with one message.
        sent = as_sent(original)
        sent["modules"].append({"id": CHAT, "type": "chat", "title": "Chat", "span": 6, "rows": 13, "tab": "home", "list_id": None})
        added = api(maya, page_path, "PUT", {"version": original["version"], **sent})
        assert added["status"] == 200, added
        chat_id = api(maya, f"/spaces/{space_id}/chats/{CHAT}")["json"]["id"]
        api(maya, f"/conversations/{chat_id}/messages", "POST", {"body": EARLIER})

        # 1. Leo signs in: his homepage's Dashboard has Group chats.
        leo = sign_in(browser, "leo", errors)
        chats = f".dashboard__section--chats{VISIBLE}"
        check("Leo's Dashboard shows Group chats", shows(leo, f"{chats} {row(EARLIER)}"))
        group = leo.locator(f"{chats} {row(EARLIER)} .dashboard__chat-group").first
        check("with the group's name on the message", group.count() == 1 and group.inner_text() == "14 Juniper Lane")

        # 2. Maya writes in Juniper's chat; Leo's open Home shows it, unread.
        api(maya, f"/conversations/{chat_id}/messages", "POST", {"body": HELLO})
        hello = f"{chats} {row(HELLO)}"
        check("Maya's new message shows on Leo's Home, with no reload", shows(leo, hello))
        check("marked unread", shows(leo, f"{hello}.is-unread .dashboard__unread-dot"))

        # 3. Leo replies from Home.
        leo.click(f"{hello} button.dashboard__reply")
        box = f"{hello} textarea.dashboard__reply-text"
        check("the reply box says where it goes", leo.get_attribute(box, "placeholder") == "Reply in 14 Juniper Lane")
        leo.fill(box, REPLY)
        leo.press(box, "Enter")

        def replied():
            found = api(maya, f"/conversations/{chat_id}")["json"]["messages"]
            return any(m["body"] == REPLY and (m["reply_to"] or {}).get("body") == HELLO for m in found)

        check("the server has Leo's reply in Juniper's chat, quoting Maya", bool(wait_for(replied)))
        leo_chat = lambda: next((c for c in api(leo, "/conversations")["json"]["conversations"] if c["id"] == chat_id), None)  # noqa: E731
        check("and the chat is read for Leo", bool(wait_for(lambda: (c := leo_chat()) and c["unread"] == 0)))
        check("Leo's Home shows his reply", shows(leo, f"{chats} {row(REPLY)}"))
        check("and Maya's message is no longer unread", shows(leo, f"{hello}:not(.is-unread)"))

        # 4. The full Dashboard: hide Juniper's chat from Home, then show it again.
        leo.click(".dashboard__more:visible")
        leo.click(f"{chats} button:has-text('Choose groups')")
        # By id: Juniper may have another Chat of its own, with the same name.
        choice = f"{chats} .dashboard__choose-list input[data-conversation-id='{chat_id}']"
        leo.uncheck(choice)
        check("hiding it reaches the server", bool(wait_for(lambda: (c := leo_chat()) and c["on_home"] is False)))
        try:
            leo.wait_for_selector(f"{chats} {row(HELLO)}", state="detached", timeout=QUICK)
            gone = True
        except Exception:
            gone = False
        check("and its messages leave Home", gone)
        leo.check(choice)
        check("showing it again brings them back", shows(leo, f"{chats} {row(HELLO)}"))
    finally:
        if chat_id:
            leo_api = locals().get("leo")
            if leo_api is not None:
                api(leo_api, f"/conversations/{chat_id}/home", "PUT", {"shown": True})
        now = api(maya, page_path)["json"]
        put = api(maya, page_path, "PUT", {"version": now["version"], **as_sent(original)})
        check("Juniper's page is put back", put["status"] == 200, str(put["status"]))

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
