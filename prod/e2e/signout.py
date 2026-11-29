"""Sign out every page a check opened, so its sign-ins don't pile up in
people's "Your devices" lists (each check signs in afresh, as a new browser)."""

from playwright.sync_api import Browser


def sign_out_all(browser: Browser) -> None:
    for context in browser.contexts:
        for page in context.pages[:1]:  # one page per context: they share the sign-in
            try:
                page.evaluate("fetch('/api/v1/auth/signout', { method: 'POST' }).then((r) => r.status)")
            except Exception:  # a closed or broken page: nothing to sign out of
                pass
