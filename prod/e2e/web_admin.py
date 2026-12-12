"""Browser check of the admin site (docs/dev_plan_admin.md).

Run with `make e2e` from prod/ (the stack must be up, with `make seed` done:
the seed makes Leo a site admin).
- Maya isn't a site admin: the admin site turns her away like a wrong password.
- Leo signs in, and every section shows without errors.
- People: search finds Maya; Leo makes an account (the link is emailed, or
  shown when email isn't set up), suspends it, turns it back on, and deletes it.
- Groups lists 14 Juniper Lane, and its page shows an invite link.
- Usage's range buttons change the chart; Features shows group chat messages.
- The admin log lists the account Leo made.
- The 3den site itself refuses the admin API (404).
"""

import os
import re
import sys
import time

from playwright.sync_api import Page, sync_playwright

ADMIN = os.environ.get("ADMIN_URL", "http://web:8090")
SITE = os.environ.get("BASE_URL", "http://web:8080")
PASSWORD = os.environ.get("DEMO_PASSWORD", "password")
QUICK = 10000  # ms

results: list[bool] = []


def check(name: str, ok: bool, extra: str = "") -> None:
    results.append(ok)
    print(("PASS " if ok else "FAIL ") + name + (f"  ({extra})" if extra and not ok else ""))


def sign_in(page: Page, username: str) -> None:
    page.goto(f"{ADMIN}/")
    page.wait_for_selector(".signin__form", timeout=QUICK)
    page.fill("input[name=login]", username)
    page.fill("input[name=password]", PASSWORD)
    page.click(".signin__form button[type=submit]")


def open_section(page: Page, hash_: str, ready: str) -> bool:
    page.goto(f"{ADMIN}/#{hash_}")
    try:
        page.wait_for_selector(ready, timeout=QUICK)
        return True
    except Exception:
        return False


def main() -> int:
    stamp = str(int(time.time()))[-6:]
    username = f"admin.check{stamp}"
    with sync_playwright() as p:
        browser = p.chromium.launch()
        context = browser.new_context(viewport={"width": 1280, "height": 900})
        page = context.new_page()
        errors: list[str] = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on(
            "console",
            lambda m: m.type == "error"
            and not re.search(r"status of (401|404|409)", m.text)
            and errors.append(m.text),
        )
        # Answer every confirm() with yes.
        page.on("dialog", lambda d: d.accept())

        # Not a site admin.
        sign_in(page, "maya")
        page.wait_for_selector(".form-error:not(:empty)", timeout=QUICK)
        check(
            "Maya (not a site admin) is turned away",
            "don’t match" in page.inner_text(".form-error"),
            page.inner_text(".form-error"),
        )

        # Leo.
        page.fill("input[name=login]", "leo")
        page.fill("input[name=password]", PASSWORD)
        page.click(".signin__form button[type=submit]")
        page.wait_for_selector(".topbar", timeout=QUICK)
        check("Leo signs in", "Leo" in page.inner_text(".topbar__me"))
        check("The environment shows", page.inner_text(".env").strip().lower() == "development")

        check("Overview shows", open_section(page, "overview", ".health"))
        check("Infrastructure shows", open_section(page, "infrastructure", ".meter"))
        check(
            "Infrastructure says AWS isn't connected",
            "isn’t connected" in page.inner_text(".content"),
        )

        # People: search.
        check("People shows", open_section(page, "people", ".table--people"), "; ".join(errors[:3]))
        page.fill("input.search", "maya")
        # Polled from here: the admin site's Content-Security-Policy doesn't
        # let Playwright evaluate a waiting function's text in the page.
        for _ in range(40):
            rows = page.locator(".table--people tbody tr")
            texts = rows.all_inner_texts()
            if texts and all("maya" in t.lower() for t in texts):
                break
            page.wait_for_timeout(250)
        check("Search finds Maya", "Maya" in page.inner_text(".table--people"))

        # Make an account.
        page.click("details.make > summary")
        page.fill(".make-form input[name=name]", "Admin Check")
        page.fill(".make-form input[name=username]", username)
        page.fill(".make-form input[name=email]", f"{username}@example.com")
        page.click(".make-form button[type=submit]")
        page.wait_for_selector(".make-result .notice", timeout=QUICK)
        result = page.inner_text(".make-result")
        copy = page.query_selector(".make-result .copy__input")
        link_shown = copy is not None and "set-password.html#" in copy.input_value()
        check("Making an account emails a link (or shows it)", "Emailed" in result or link_shown, result)

        # Their page: suspend, turn back on, delete.
        page.click(f".make-result a:has-text('@{username}')")
        page.wait_for_selector(".actions", timeout=QUICK)
        page.click(".actions button:has-text('Suspend')")
        page.wait_for_selector(".page-head .badge--bad", timeout=QUICK)
        check("Suspend marks them suspended", "suspended" in page.inner_text(".page-head"))
        page.click(".actions button:has-text('Turn the account back on')")
        try:
            page.wait_for_selector(".page-head .badge--bad", state="detached", timeout=QUICK)
            back_on = True
        except Exception:
            back_on = False
        check("Turning it back on clears it", back_on)
        page.click(".actions button:has-text('Delete the account')")
        page.wait_for_selector("h1:has-text('Account deleted')", timeout=QUICK)
        check("Delete deletes the account", f"@{username}" in page.inner_text(".content"))
        open_section(page, "people", ".table--people")
        page.fill("input.search", username)
        gone = False
        for _ in range(40):
            if page.query_selector(".people-list .muted") and "0 people found" in page.inner_text(".people-list"):
                gone = True
                break
            page.wait_for_timeout(250)
        check("It's gone from People", gone, page.inner_text(".people-list")[:120])

        # Groups.
        check("Groups shows", open_section(page, "groups", ".table"))
        check("Groups lists 14 Juniper Lane", "14 Juniper Lane" in page.inner_text(".content"))
        page.click("a:has-text('14 Juniper Lane')")
        page.wait_for_selector(".invite", timeout=QUICK)
        if page.query_selector(".invite .copy__input") is None:
            page.click(".invite button:has-text('Make an invite link')")
            page.wait_for_selector(".invite .copy__input", timeout=QUICK)
        check(
            "The group's invite link shows",
            "#join-" in page.input_value(".invite .copy__input"),
        )

        # Usage: the range changes the chart's labels.
        check("Usage shows", open_section(page, "usage", ".chart"))
        page.click(".range__button[data-range=day]")
        page.wait_for_selector(".range__button[data-range=day].is-on", timeout=QUICK)
        day_labels = page.inner_text(".chart-box")
        page.click(".range__button[data-range=week]")
        page.wait_for_selector(".range__button[data-range=week].is-on", timeout=QUICK)
        week_labels = page.inner_text(".chart-box")
        check(
            "Usage's range buttons change the chart",
            "12am" in day_labels and "12am" not in week_labels,
        )
        check("The when-people-use-3den map shows", page.query_selector(".heat") is not None)

        # Features.
        check("Features shows", open_section(page, "features", ".feature"))
        check(
            "Features counts group chat messages",
            page.query_selector(".feature[data-key=messages_group]") is not None
            and "Group chat messages" in page.inner_text(".content"),
        )

        # The admin log.
        check("The admin log shows", open_section(page, "log", ".table--log"))
        check(
            "It lists the account Leo made",
            page.query_selector("[data-action=person_made]") is not None
            and "Admin Check" in page.inner_text(".table--log"),
        )

        # The site's phone width: no sideways scrolling of the page itself.
        page.set_viewport_size({"width": 390, "height": 800})
        for section, ready in [("usage", ".chart"), ("people", ".table--people"), ("infrastructure", ".meter")]:
            open_section(page, section, ready)
            wide = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            check(f"No sideways scrolling at phone width ({section})", wide <= 1, f"{wide}px too wide")

        check("No errors in the browser", not errors, "; ".join(errors[:3]))

        # The 3den site refuses the admin API.
        status = page.request.get(f"{SITE}/api/admin/me").status
        check("The 3den site refuses /api/admin (404)", status == 404, str(status))

        # Sign out.
        page.set_viewport_size({"width": 1280, "height": 900})
        page.goto(f"{ADMIN}/#overview")
        page.wait_for_selector(".topbar", timeout=QUICK)
        page.click(".topbar button:has-text('Sign out')")
        page.wait_for_selector(".signin__form", timeout=QUICK)
        check("Sign out shows the sign-in screen", True)
        browser.close()

    passed = sum(results)
    print(f"web_admin: {passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
