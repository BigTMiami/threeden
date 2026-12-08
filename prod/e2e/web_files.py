"""Browser check of a group's Files on the server (Cycle 15), in two windows.

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done).
Files go to the S3 stand-in (SeaweedFS), through Caddy, as on the Mac.
A Files module is put on 14 Juniper Lane's page first.
- Maya uploads the lease (a PDF) and a photo of the porch from the Files
  page. The server has both, ready; the photo was shrunk to a JPEG.
- Leo's open Files page shows them with no reload, and he opens both.
- Maya makes a "House" folder and moves the lease into it; the server has
  the move. She opens the photo, then deletes the folder: the lease goes
  with it, and the photo stays.
Juniper's page is put back as it was at the end.
"""

import base64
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
FILES = f"mod-files-{STAMP}"
LEASE = f"lease-{STAMP}.pdf"
PHOTO = f"porch-{STAMP}.jpg"
FOLDER = f"House {STAMP}"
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


def opened(page: Page, file_id: str) -> dict:
    """Open a file as a link on the page would: sent on to storage, then the file."""
    return page.evaluate(
        """async (id) => {
            const r = await fetch('/api/v1/files/' + id + '/open');
            const bytes = (await r.arrayBuffer()).byteLength;
            return { status: r.status, type: r.headers.get('content-type'), bytes,
                     how: r.headers.get('content-disposition') };
        }""",
        file_id,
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


def a_photo(page: Page) -> bytes:
    """A 3000×2000 JPEG, drawn in the browser (bigger than photos are kept)."""
    data_url = page.evaluate(
        """() => { const c = document.createElement('canvas'); c.width = 3000; c.height = 2000;
                   const g = c.getContext('2d'); g.fillStyle = '#4a7'; g.fillRect(0, 0, 3000, 2000);
                   g.fillStyle = '#fff'; g.fillRect(500, 500, 1000, 600);
                   return c.toDataURL('image/jpeg', 0.95); }"""
    )
    return base64.b64decode(data_url.split(",", 1)[1])


A_PDF = b"%PDF-1.4\n1 0 obj << /Type /Catalog >> endobj\ntrailer << /Root 1 0 R >>\n%%EOF\n" * 40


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
    files_path = f"/spaces/{space_id}/files/{FILES}"
    original = api(maya, page_path)["json"]

    def on_server(name: str) -> dict | None:
        return next((f for f in api(maya, files_path)["json"].get("files", []) if f["name"] == name), None)

    try:
        # A Files module on Juniper's page (as the website's editor would add it).
        sent = as_sent(original)
        sent["modules"].append({"id": FILES, "type": "vault", "title": "Files", "span": 6, "rows": 12, "tab": "home", "list_id": None})
        added = api(maya, page_path, "PUT", {"version": original["version"], **sent})
        assert added["status"] == 200, added

        # Both open the group's page (so it's loaded), then the Files page.
        for who in (maya, leo):
            who.goto(f"{BASE}/index.html#space-{space_id}")
            who.wait_for_load_state("networkidle")
            shows(who, f"[data-module-id='{FILES}']{VISIBLE}")
            who.goto(f"{BASE}/index.html#module-{FILES}")
            who.wait_for_load_state("networkidle")
        check("the Files page opens", shows(maya, f".vault-page__new button{VISIBLE}"))

        # 1. Maya uploads the lease and a photo.
        maya.click(f".vault-page__new button{VISIBLE}")
        menu = [b.strip() for b in maya.locator(f".vault__menu-label{VISIBLE}").all_inner_texts()]
        check("New offers only Upload files and Folder here", sorted(menu) == ["Folder", "Upload files"], str(menu))
        # Upload files opens the file picker; the check hands it the two files.
        # (Another Files module on the page has its own picker, so picking
        # "the first file input" could pick that one.)
        photo_bytes = a_photo(maya)
        with maya.expect_file_chooser() as chooser:
            maya.click(f".vault__menu-label:has-text('Upload files'){VISIBLE}")
        chooser.value.set_files(
            [
                {"name": LEASE, "mimeType": "application/pdf", "buffer": A_PDF},
                {"name": PHOTO, "mimeType": "image/jpeg", "buffer": photo_bytes},
            ]
        )
        lease = wait_for(lambda: on_server(LEASE))
        photo = wait_for(lambda: on_server(PHOTO))
        check("the server has the lease, ready", bool(lease and lease["status"] == "ready" and lease["size"] == len(A_PDF)))
        check(
            "the photo was shrunk before upload",
            bool(photo and photo["type"] == "image/jpeg" and photo["size"] < len(a_photo(maya))),
            str(photo and photo["size"]),
        )

        # 2. Leo's open page shows both, and he opens them.
        check("Leo's open Files page shows the lease, with no reload", shows(leo, f".vault-item__name:has-text('{LEASE}'){VISIBLE}"))
        if lease and photo:
            got = opened(leo, lease["id"])
            check("Leo opens the lease", got["status"] == 200 and got["bytes"] == len(A_PDF), str(got))
            got = opened(leo, photo["id"])
            check("Leo opens the photo", got["status"] == 200 and got["type"] == "image/jpeg", str(got))
            olive_like = api(leo, f"/files/{lease['id']}/link")
            check("a download link comes with the file's name", LEASE in olive_like["json"].get("url", ""), str(olive_like))

        # 3. Maya makes a folder and moves the lease into it.
        maya.click(f".vault-page__new button{VISIBLE}")
        maya.click(f".vault__menu-item[data-action='folder']{VISIBLE}")
        maya.fill(f".vault__create-form input[aria-label='Name']{VISIBLE}", FOLDER)
        maya.click(f".vault__create-form button[type=submit]{VISIBLE}")
        folder = wait_for(lambda: next((f for f in api(maya, files_path)["json"]["folders"] if f["name"] == FOLDER), None))
        check("the server has the folder", folder is not None)
        maya.click(f"button[aria-label='More for “{LEASE}”']{VISIBLE}")
        maya.click(f"[role=menuitem]:has-text('Move'){VISIBLE}")
        maya.select_option(f"select[aria-label='Move \"{LEASE}\" to']{VISIBLE}", label=f"— {FOLDER}")
        maya.click(f".vault-move button[type=submit]{VISIBLE}")
        moved = wait_for(lambda: (f := on_server(LEASE)) and folder and f["folder_id"] == folder["id"])
        check("the server has the lease in the folder", bool(moved))

        # 4. Maya opens the photo from its picture: it shows, from the server.
        maya.click(f"button[aria-label='Open {PHOTO}']{VISIBLE}")
        check("the photo shows when opened", shows(maya, f"img.vault-file__image[src*='/api/v1/files/']{VISIBLE}"))
        maya.click(f".vault__back{VISIBLE}, .vault-file a:has-text('Back'){VISIBLE}, button:has-text('Back to'){VISIBLE}")

        # 5. Maya deletes the folder, with the lease in it.
        maya.click(f"button[aria-label='More for “{FOLDER}”']{VISIBLE}")
        maya.click(f"[role=menuitem]:has-text('Delete'){VISIBLE}")
        gone = wait_for(lambda: on_server(LEASE) is None and not api(maya, files_path)["json"]["folders"])
        check("the folder and the lease are gone from the server", bool(gone))
        check("the photo is still there", on_server(PHOTO) is not None)
        if lease:
            after = wait_for(lambda: opened(leo, lease["id"])["status"] == 404)
            check("and the lease can't be opened any more", bool(after))
    finally:
        now = api(maya, page_path)["json"]
        put = api(maya, page_path, "PUT", {"version": now["version"], **as_sent(original)})
        check("Juniper's page is put back", put["status"] == 200, str(put["status"]))

    check("no script errors", not errors, "; ".join(errors[:3]))
    sign_out_all(browser)
    browser.close()

print(f"\n{sum(results)}/{len(results)} passed")
sys.exit(0 if all(results) else 1)
