"""Browser check of group covers and inviting people (Cycle 17).

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
- Leo makes a group with a cover photo. The server has the photo as the
  group's cover, and the group's page and the Groups page show it.
- Maya has her Groups page open. Leo invites her by username from Group
  settings › Members, and she shows there as invited.
- Maya's open Groups page shows the invitation, with no reload. She
  accepts, and she's in the group.
Leo deletes the group at the end.
"""

import os
import re
import struct
import sys
import time
import zlib

from playwright.sync_api import Browser, Page, sync_playwright

from signout import sign_out_all

BASE = os.environ.get("BASE_URL", "http://web:8080")
PASSWORD = os.environ.get("DEMO_PASSWORD", "password")
NAME = f"Porch club {int(time.time())}"
QUICK = 10000  # ms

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


def toast(page: Page, text: str) -> bool:
    return shows(page, f".toast:has-text('{text}')")


def photo(width: int = 64, height: int = 32) -> bytes:
    """A small orange PNG, made here so the check needs no picture file."""
    row = b"\x00" + b"\xe0\x80\x40" * width
    raw = zlib.compress(row * height)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    leo = sign_in(browser, "leo", errors)
    group_id = None
    try:
        # 1. Leo makes a group with a cover photo.
        leo.goto(f"{BASE}/index.html#new-group")
        leo.wait_for_load_state("networkidle")
        leo.fill("input[aria-label='Group name']", NAME)
        leo.set_input_files(
            ".new-group__cover input[type=file]",
            files=[{"name": "porch.png", "mimeType": "image/png", "buffer": photo()}],
        )
        check("the form shows the photo before the group is made", shows(leo, ".new-group__cover-preview:not([hidden])"))
        leo.click(".new-group-form button[type=submit]")
        leo.wait_for_url(re.compile(r"#space-[0-9a-f-]{36}$"), timeout=15000)
        group_id = leo.url.split("#space-")[1]
        made = api(leo, f"/spaces/{group_id}")["json"]
        cover = made.get("cover", {})
        check("the server has the photo as the group's cover", cover.get("kind") == "photo" and bool(cover.get("file_id")), str(cover))
        file_id = cover.get("file_id") or "none"
        check("the group's page shows it", shows(leo, f".space-header [style*='{file_id}']"))
        leo.goto(f"{BASE}/index.html#groups")
        tile = f".group-tile:has-text('{NAME}') .group-tile__cover"
        found = shows(leo, f"{tile}[style*='{file_id}']")
        check("and so does its tile on the Groups page", found, "" if found else (leo.locator(tile).first.get_attribute("style") if leo.locator(tile).count() else leo.inner_text("main")[:300]))

        # 2. Maya has her Groups page open; Leo invites her by username.
        maya = sign_in(browser, "maya", errors)
        maya.goto(f"{BASE}/index.html#groups")
        maya.wait_for_load_state("networkidle")
        leo.goto(f"{BASE}/index.html#settings-{group_id}--members")
        box = ".settings-section:has(h2:has-text('Invite people'))"
        check("Members has Invite people", shows(leo, box))
        leo.fill(f"{box} input[aria-label='Username of the person to invite']", "@maya")
        leo.click(f"{box} button[type=submit]")
        check("inviting says so", toast(leo, "Invited Maya"))
        check("and Maya shows as invited", shows(leo, f"{box} .members-list__row:has-text('Maya'):has-text('waiting for an answer')"))
        invited = api(leo, f"/spaces/{group_id}/invitations")["json"]
        check("the server has the invitation", [i["account"]["username"] for i in invited] == ["maya"], str(invited))

        # 3. Maya's open Groups page shows it, with no reload; she accepts.
        row = f".invitations .explore-list__row:has-text('{NAME}')"
        check("Maya's Groups page shows the invitation, with no reload", shows(maya, row))
        said = maya.inner_text(row) if maya.locator(row).count() else ""
        check("saying who invited her", bool(re.search(r"Leo[\w ]* invited you", said)), said)
        maya.click(f"{row} button:has-text('Accept')")
        check("accepting opens the group", shows(maya, ".space-header") and maya.url.endswith(f"#space-{group_id}"))
        me = api(maya, f"/spaces/{group_id}")["json"]
        check("and she's in it", me.get("role") == "member", str(me.get("role")))
        check("the invitation is gone", api(leo, f"/spaces/{group_id}/invitations")["json"] == [])
    finally:
        if group_id:
            gone = api(leo, f"/spaces/{group_id}", "DELETE")
            check("Leo deletes the group", gone["status"] == 204, str(gone["status"]))

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
