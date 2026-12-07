"""Browser check of making groups and bringing people in (Cycle 6).

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
Maya makes a group on the web and copies its invite link. Someone signed
out, told sign-up is invite-only, opens the link and makes an account,
which joins the group (Cycle 8). Leo pastes the invite into Groups → Join
with a link and joins; Maya makes him an admin, and the group's history
says so. Then Maya asks to join Eastside Mutual Aid
(public, ask to join) and Grace declines. Maya deletes her group at the end,
so the seeded data is as it was.
"""

import os
import re
import sys
import time

from playwright.sync_api import Browser, Page, sync_playwright

from signout import sign_out_all

BASE = os.environ.get("BASE_URL", "http://web:8080")
PASSWORD = os.environ.get("DEMO_PASSWORD", "password")

results: list[bool] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({extra})" if extra and not ok else ""))


def new_page(browser: Browser, who: str, errors: list[str]) -> Page:
    page = browser.new_context(viewport={"width": 1280, "height": 900}).new_page()
    page.on("pageerror", lambda e: errors.append(f"{who}: {e}"))
    # Expected: 401 before signing in, 403/404 for what someone may not see.
    page.on(
        "console",
        lambda m: m.type == "error"
        and not re.search(r"status of (401|403|404)", m.text)
        and errors.append(f"{who}: {m.text}"),
    )
    page.on("dialog", lambda d: d.accept())  # "Delete … for everyone?"
    return page


def sign_in(browser: Browser, username: str, errors: list[str]) -> Page:
    page = new_page(browser, username, errors)
    sign_in_here(page, username)
    return page


def sign_in_here(page: Page, username: str) -> None:
    page.goto(f"{BASE}/index.html#signin")
    page.wait_for_selector(".auth")
    page.fill("input[autocomplete='username']", username)
    page.fill("input[aria-label='Password']", PASSWORD)
    page.click("form.auth__form button[type=submit]")
    page.wait_for_function("!document.body.classList.contains('is-signed-out')", timeout=10000)
    # A first sign-in in a new browser shows two seconds of "Welcome to 3den",
    # then the homepage: wait it out, or it takes over the next page opened.
    page.wait_for_timeout(2600)
    settle(page)


def sign_out_from_menu(page: Page) -> None:
    page.locator("button[aria-label$=': account menu']:visible").first.click()
    page.locator(".account-menu__sign-out:visible").first.click()
    page.wait_for_function("document.body.classList.contains('is-signed-out')")
    settle(page)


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


def invite_only(page: Page) -> None:
    """Make this page's /api/health say sign-up is invite-only (SIGNUP_MODE=invite).

    The stack itself stays open, so only what the page shows changes."""

    def answer(route) -> None:
        health = route.fetch().json()
        route.fulfill(json={**health, "signup": "invite"})

    page.route("**/api/health", answer)


def settle(page: Page) -> None:
    """Wait until the page has stopped loading (the first sync redraws it)."""
    page.wait_for_load_state("networkidle")
    page.wait_for_timeout(300)


def toast(page: Page, text: str) -> bool:
    try:
        page.wait_for_selector(f".toast:has-text('{text}')", timeout=8000)
        return True
    except Exception:
        return False


SCREENSHOTS = os.environ.get("SCREENSHOTS")  # a folder: on a crash, each page's screenshot goes there


def run(browser: Browser, errors: list[str]) -> None:
    name = f"Check club {int(time.time())}"

    # Maya makes a group.
    maya = sign_in(browser, "maya", errors)
    maya.goto(f"{BASE}/index.html#new-group")
    settle(maya)
    maya.fill("input[aria-label='Group name']", name)
    maya.fill("textarea[aria-label='Description']", "Made by the browser check")
    maya.click(".new-group-form button[type=submit]")
    maya.wait_for_url(re.compile(r"#space-[0-9a-f-]{36}$"), timeout=10000)
    group_id = maya.url.split("#space-")[1]
    made = api(maya, f"/spaces/{group_id}")["json"]
    check("a new group is made on the server", made.get("name") == name and made.get("role") == "owner", str(made))
    maya.wait_for_selector(".module-frame[data-module-id$='--calendar']")
    check("and opens, saying it's on the server", name in maya.inner_text(".space-header"))

    # Her invite link: the directory (the group's member count) leads to
    # Group settings › Members, where it shows straight away.
    maya.goto(f"{BASE}/index.html#directory-{group_id}")
    maya.click("a.directory__invite", timeout=10000)
    maya.wait_for_url(re.compile(f"#settings-{group_id}--members$"))
    settle(maya)
    check("the directory's Manage members leads to the link", maya.locator(".invite-link__field").count() == 1)
    link = maya.input_value(".invite-link__field")
    code = link.split("#join-")[-1]
    live = api(maya, f"/spaces/{group_id}/invite")["json"]["invite"]
    check("the invite link is the server's", live and live["code"] == code, link)

    # Someone signed out, on a server whose sign-up is invite-only (this
    # browser is told so: /api/health answers "signup": "invite"). Create
    # account says to get an invite link; the link offers to make an
    # account, which joins the group as it's made.
    stranger = new_page(browser, "signed out", errors)
    invite_only(stranger)
    stranger.goto(f"{BASE}/index.html#signup")
    stranger.wait_for_selector(".auth")
    settle(stranger)
    check(
        "invite-only: Create account asks for an invite link instead",
        "invite-only for now" in stranger.inner_text(".auth")
        and stranger.locator("input[aria-label='Your name']").count() == 0,
    )
    stranger.goto(f"{BASE}/index.html#join-{code}")
    stranger.wait_for_selector(".join-page__name", timeout=10000)
    check(
        "signed out, the invite shows the group",
        stranger.inner_text(".join-page__name") == name
        and "Make an account to join" in stranger.inner_text(".join-page"),
    )
    stranger.click(".join-page button.button--primary")
    stranger.wait_for_selector("input[aria-label='Your name']", timeout=10000)
    check("which opens sign-up, saying so", f"join {name}" in stranger.inner_text(".auth__invite"))
    newcomer = f"web.join{int(time.time()) % 1_000_000}"
    settle(stranger)
    for label, value in {
        "Your name": "Newcomer Check",
        "Username": newcomer,
        "Email": f"{newcomer}@example.com",
        "Password": "correct horse battery",
    }.items():
        stranger.fill(f"input[aria-label='{label}']", value)
    stranger.click("form.auth__form button[type=submit]")
    try:
        stranger.wait_for_url(re.compile(f"#space-{group_id}$"), timeout=10000)
        arrived = True
    except Exception:
        arrived = False
    check("making the account opens the group", arrived, stranger.url)
    check(
        "and they're a member",
        api(stranger, f"/spaces/{group_id}")["json"].get("role") == "member",
    )

    # Leo got the invite from the iPhone app, as a message: he pastes all of
    # it into Groups → Join with a link, and joins.
    leo = sign_in(browser, "leo", errors)
    leo.goto(f"{BASE}/index.html#groups")
    leo.click(".groups-page__join-link", timeout=10000)
    leo.fill(".join-link input", "Join it on 3den. With the 3den app: threeden://join/nope")
    leo.click(".join-link__actions button")
    check(
        "Join with a link says when it isn't an invite",
        "isn’t an invite" in leo.inner_text(".join-link__problem"),
    )
    leo.fill(".join-link input", f"Join {name} on 3den: {link}\n\nWith the 3den app: threeden://join/{code}")
    leo.click(".join-link__actions button")
    leo.wait_for_selector(".join-page__name", timeout=10000)
    kicker = leo.text_content(".join-page__kicker") or ""
    check("Leo sees who invited him", kicker.startswith("Maya") and "invited you" in kicker, kicker)
    leo.click(".join-page button.button--primary")
    leo.wait_for_url(re.compile(f"#space-{group_id}$"), timeout=10000)
    check("Leo joins", api(leo, f"/spaces/{group_id}")["json"].get("role") == "member")
    leo.wait_for_selector(".space-header")
    check("and sees the group", name in leo.inner_text(".space-header"))

    # Maya makes him an admin (Members → role → Save).
    maya.goto(f"{BASE}/index.html#settings-{group_id}--members")
    maya.reload()
    settle(maya)
    maya.wait_for_selector("select[aria-label=\"Leo L's role\"], select[aria-label^='Leo']", timeout=10000)
    maya.select_option("select[aria-label^='Leo']", "admin")
    maya.click(".settings-save-bar button.button--primary")
    check("saving says so", toast(maya, "Changes saved"))
    members = api(maya, f"/spaces/{group_id}/members")["json"]
    leo_role = next((m["role"] for m in members if m["account"]["username"] == "leo"), None)
    check("Leo is an admin on the server", leo_role == "admin", str(leo_role))
    maya.wait_for_selector(".group-history__entry", timeout=10000)
    history = maya.inner_text(".group-history__entry")
    check("the history says who did it", re.match(r"Maya .* made Leo .* an admin", history) is not None, history)

    # Maya asks to join Eastside Mutual Aid (public, ask to join); Grace says no.
    aid = next(s for s in api(leo, "/me/spaces")["json"] if s["slug"] == "mutualaid")
    api(maya, f"/spaces/{aid['id']}/join", "DELETE")  # from an earlier run
    maya.goto(f"{BASE}/index.html#space-{aid['id']}")
    ask = maya.wait_for_selector(".space-header button:has-text('Ask to join')", timeout=10000)
    ask.click()
    check("asking to join says so", toast(maya, "Asked to join"))
    grace = sign_in(browser, "grace", errors)
    grace.goto(f"{BASE}/index.html#settings-{aid['id']}--members")
    grace.reload()
    settle(grace)
    grace.wait_for_selector(".settings-section:has-text('Requests to join')", timeout=10000)
    check("Grace sees Maya's request", "Maya" in grace.inner_text(".settings-section:has-text('Requests to join')"))
    grace.click(".settings-section:has-text('Requests to join') .link-button--danger")
    grace.wait_for_timeout(1000)
    check("and declines it", api(grace, f"/spaces/{aid['id']}/join-requests")["json"] == [])

    # Leo signs out on the group's page, and Maya signs in in the same tab:
    # her groups load. (Signing out there once left a finished sync behind,
    # and no sync ran again until the page was reloaded.)
    leo.goto(f"{BASE}/index.html#space-{group_id}")
    settle(leo)
    sign_out_from_menu(leo)
    synced: list[str] = []
    leo.on("request", lambda r: r.url.endswith("/api/v1/me/spaces") and synced.append(r.url))
    sign_in_here(leo, "maya")
    check("signing in after signing out on a group's page loads your groups", bool(synced))
    leo.goto(f"{BASE}/index.html#space-{group_id}")
    try:
        leo.wait_for_selector(".module-frame[data-module-id$='--calendar']", timeout=10000)
        shown = name in leo.inner_text(".space-header") and "Join" not in leo.inner_text(".space-header")
    except Exception:
        shown = False
    check("and her group opens as hers", shown)

    # Maya deletes her group (General → Delete, confirmed).
    maya.goto(f"{BASE}/index.html#settings-{group_id}")
    settle(maya)
    maya.click("button:has-text('Delete this group')")
    check("deleting says so", toast(maya, "Deleted"))
    check("and it's gone from the server", api(maya, f"/spaces/{group_id}")["status"] == 404)



with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    try:
        run(browser, errors)
    finally:
        if SCREENSHOTS:
            for i, context in enumerate(browser.contexts):
                for page in context.pages:
                    page.screenshot(path=f"{SCREENSHOTS}/groups-{i}.png")
    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
