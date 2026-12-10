"""Browser check of your profile and photo (Cycle 19).

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
- Leo saves his own username without "@leo is taken." (the demo's pretend
  Leo used to get in the way).
- He adds a photo and a bio in Account settings > Profile. The server keeps
  them, and they're still there after a reload.
- A username someone else has gets the server's "@maya is taken."
- Maya, in 14 Juniper Lane with him, gets his photo, and it opens.
Leo removes the photo and bio at the end.
"""

import os
import re
import struct
import sys
import zlib

from playwright.sync_api import Browser, Page, sync_playwright

from signout import sign_out_all

BASE = os.environ.get("BASE_URL", "http://web:8080")
PASSWORD = os.environ.get("DEMO_PASSWORD", "password")
QUICK = 10000  # ms
BIO = "Bikes everywhere. Guitar in Porch Lights."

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
        and not re.search(r"status of (400|401|403|404|409)", m.text)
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


def photo(width: int = 300, height: int = 200, rgb: bytes = b"\x30\x90\x60") -> bytes:
    """A plain PNG, made here so the check needs no picture file."""
    row = b"\x00" + rgb * width
    raw = zlib.compress(row * height)

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))

    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", raw) + chunk(b"IEND", b"")


def open_profile(page: Page) -> None:
    page.goto(f"{BASE}/index.html#account")
    page.wait_for_load_state("networkidle")
    page.wait_for_selector(".account-preview", timeout=QUICK)


def save(page: Page) -> str:
    """Press Save profile; returns the error shown, or '' once it's saved."""
    page.evaluate("document.querySelectorAll('.toast').forEach(t => t.remove())")
    page.click("button:has-text('Save profile')")
    try:
        page.wait_for_function(
            """() => document.querySelector('.account-preview')?.closest('form')?.querySelector('.form-error')?.textContent
                  || [...document.querySelectorAll('.toast')].some(t => t.textContent.includes('Profile saved'))""",
            timeout=QUICK,
        )
    except Exception:
        return "nothing happened: " + page.evaluate("document.querySelector('.toast')?.textContent || ''")
    return page.evaluate("document.querySelector('.account-preview')?.closest('form')?.querySelector('.form-error')?.textContent || ''")


with sync_playwright() as p:
    browser = p.chromium.launch()
    errors: list[str] = []
    leo = sign_in(browser, "leo", errors)
    try:
        # 1. Leo's own username isn't "taken".
        open_profile(leo)
        check("Leo can save his profile as it is", save(leo) == "")

        # 2. A photo and a bio.
        open_profile(leo)
        leo.click(".account-preview__edit")
        leo.set_input_files(
            "#avatar-editor input[type=file]",
            files=[{"name": "me.png", "mimeType": "image/png", "buffer": photo()}],
        )
        leo.fill("textarea[aria-label='About you']", BIO)
        shown = save(leo)
        check("he saves a photo and a bio", shown == "", shown)
        me = api(leo, "/me")["json"]
        photo_id = me.get("photo_id") or "none"
        check("the server keeps the photo", bool(me.get("photo_id")), str(me))
        check("and the bio", me.get("bio") == BIO, str(me.get("bio")))
        leo.reload()
        open_profile(leo)
        check(
            "after a reload, his picture is the photo",
            leo.locator(f".account-preview .avatar--photo[style*='{photo_id}']").count() == 1,
        )
        check(
            "and the bio is still there",
            leo.input_value("textarea[aria-label='About you']") == BIO,
        )

        # 3. Someone else's username.
        leo.fill("input[aria-label='Username']", "maya")
        shown = save(leo)
        check("Maya's username is taken", shown == "@maya is taken.", shown)
        check("and Leo keeps his", api(leo, "/me")["json"].get("username") == "leo")

        # 4. Maya gets his photo.
        maya = sign_in(browser, "maya", errors)
        leo_id = me.get("id")
        member_photo = maya.evaluate(
            "async (id) => (await import('/js/state/store.js')).getMember('m-' + id)?.photo ?? ''", leo_id
        )
        check("Maya's browser has Leo's photo", photo_id in member_photo, member_photo)
        opened = maya.evaluate(
            "async (id) => { const r = await fetch(`/api/v1/photos/${id}/open`); return [r.status, r.headers.get('content-type')]; }",
            photo_id,
        )
        check("and it opens as a picture", opened[0] == 200 and opened[1].startswith("image/"), str(opened))
    finally:
        gone = api(leo, "/me", "PATCH", {"photo_id": None, "bio": ""})
        check("Leo removes his photo and bio", gone["status"] == 200 and gone["json"]["photo_id"] is None)

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
