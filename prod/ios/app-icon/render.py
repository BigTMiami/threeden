"""Render app-icon.html to the app's 1024 × 1024 icon (`make ios-icon`).

Runs in the browser-check container (Chromium, and the Liberation Serif
font), with prod/ios mounted at /srv/ios.
"""

from pathlib import Path

from playwright.sync_api import sync_playwright

HERE = Path(__file__).parent
OUT = HERE.parent / "ThreeDen/Assets.xcassets/AppIcon.appiconset/AppIcon.png"

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1024, "height": 1024})
    page.goto((HERE / "app-icon.html").as_uri())
    page.evaluate("document.fonts.ready")
    if not page.evaluate("document.fonts.check(\"368px 'Liberation Serif'\")"):
        raise SystemExit("Liberation Serif isn't installed here; run this with `make ios-icon`.")
    page.locator(".icon").screenshot(path=str(OUT))
    browser.close()

print(f"Wrote {OUT.relative_to(HERE.parent.parent)}")
