"""Browser check of small group and event pictures (Cycle 18).

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
- Leo makes a group with a cover photo. The server keeps a small square
  of it too.
- He adds an event to it, then gives the event a cover photo with Change
  cover on its page. The server keeps the event's cover and its small
  square, and the cover is still there after a reload.
- Home's Coming up shows the event's small picture, with the group's on
  its corner. Events from groups with no cover show the group's initials.
Leo deletes the group at the end.
"""

import os
import re
import struct
import sys
import time
import zlib
from datetime import UTC, datetime, timedelta

from playwright.sync_api import Browser, Page, sync_playwright

from signout import sign_out_all

BASE = os.environ.get("BASE_URL", "http://web:8080")
PASSWORD = os.environ.get("DEMO_PASSWORD", "password")
STAMP = int(time.time())
NAME = f"Picture club {STAMP}"
TITLE = f"Picnic {STAMP}"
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


def photo(width: int = 96, height: int = 48, rgb: bytes = b"\xe0\x80\x40") -> bytes:
    """A plain PNG, made here so the check needs no picture file."""
    row = b"\x00" + rgb * width
    raw = zlib.compress(row * height)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def wait_for(get, ok, seconds: float = 10):
    """Ask again until `ok` says yes (or time runs out). Returns the last answer."""
    end = time.time() + seconds
    value = get()
    while not ok(value) and time.time() < end:
        time.sleep(0.4)
        value = get()
    return value


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    leo = sign_in(browser, "leo", errors)
    group_id = None
    try:
        # 1. Leo makes a group with a cover photo: the server keeps a small square too.
        leo.goto(f"{BASE}/index.html#new-group")
        leo.wait_for_load_state("networkidle")
        leo.fill("input[aria-label='Group name']", NAME)
        leo.set_input_files(
            ".new-group__cover input[type=file]",
            files=[{"name": "club.png", "mimeType": "image/png", "buffer": photo()}],
        )
        leo.click(".new-group-form button[type=submit]")
        leo.wait_for_url(re.compile(r"#space-[0-9a-f-]{36}$"), timeout=15000)
        group_id = leo.url.split("#space-")[1]
        cover = api(leo, f"/spaces/{group_id}")["json"].get("cover", {})
        check("the group's cover has its photo", bool(cover.get("file_id")), str(cover))
        check("and a small square of it", bool(cover.get("small_file_id")), str(cover))
        group_small = cover.get("small_file_id") or "none"

        # 2. An event in it, tomorrow; Leo gives it a cover on its page.
        starts = (datetime.now(UTC) + timedelta(days=1)).replace(microsecond=0)
        made = api(
            leo,
            f"/spaces/{group_id}/events",
            "POST",
            {"title": TITLE, "starts_at": starts.isoformat(), "time_zone": "America/Chicago"},
        )
        check("Leo adds an event", made["status"] == 201, str(made))
        event_id = made["json"]["id"]
        leo.goto(f"{BASE}/index.html#event-{event_id}")
        leo.wait_for_load_state("networkidle")
        check("its page offers Change cover", shows(leo, ".event-page__customize-button:has-text('Change cover')"))
        leo.click(".event-page__customize-button")
        check("which shows only the cover, not new sections", shows(leo, ".event-page__customize .cover-picker") and leo.locator(".event-page__add-blocks").count() == 0)
        leo.set_input_files(
            ".event-page__customize .cover-picker input[type=file]",
            files=[{"name": "picnic.png", "mimeType": "image/png", "buffer": photo(rgb=b"\x40\x90\xe0")}],
        )
        saved = wait_for(
            lambda: api(leo, f"/events/{event_id}")["json"].get("cover", {}),
            lambda c: bool(c.get("file_id")),
        )
        check("the server keeps the event's cover", saved.get("kind") == "photo" and bool(saved.get("file_id")), str(saved))
        check("with its small square, and its size", bool(saved.get("small_file_id")) and saved.get("width") == 96, str(saved))
        event_file = saved.get("file_id") or "none"
        event_small = saved.get("small_file_id") or "none"
        leo.reload()
        leo.wait_for_load_state("networkidle")
        check("after a reload, the event page still shows the cover", shows(leo, f".event-page__cover[style*='{event_file}']"))

        # 3. Home: the event's small picture, with the group's on its corner.
        home = leo.evaluate("async () => (await import('/js/state/store.js')).getPersonalSpace()?.id")
        leo.goto(f"{BASE}/index.html#space-{home}")
        leo.wait_for_load_state("networkidle")
        row = f".dashboard__row--event:has-text('{TITLE}')"
        check("Home's Coming up has the event", shows(leo, f"{row}:visible"))
        pair = f"{row} .mini-picture-pair"
        check("with the event's small picture", shows(leo, f"{pair} .mini-picture--photo[style*='{event_small}']"))
        check("and the group's on its corner", shows(leo, f"{pair} .mini-picture--corner[style*='{group_small}']"))
        check("the group's name is still in the row", NAME in (leo.inner_text(row) if leo.locator(row).count() else ""))
        check("a group with no cover shows its initials", shows(leo, ".dashboard__row--event .mini-picture--initials:visible"))

        # 4. Taking the event's cover off: the row shows the group's picture.
        current = api(leo, f"/events/{event_id}")["json"]
        api(leo, f"/events/{event_id}", "PATCH", {"version": current["version"], "cover": {"kind": "none"}})
        leo.reload()
        leo.wait_for_load_state("networkidle")
        check("without its cover, the event shows the group's picture", shows(leo, f"{row} > .mini-picture--photo[style*='{group_small}']"))
    finally:
        if group_id:
            gone = api(leo, f"/spaces/{group_id}", "DELETE")
            check("Leo deletes the group", gone["status"] == 204, str(gone["status"]))

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
