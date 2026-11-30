"""Render tools/og.html (1200x630) into public/assets/og.jpg, the default link-preview image.
Needs Playwright's Chromium (on home: pip --user playwright, already set up for chisa)."""
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent

with sync_playwright() as p:
    browser = p.chromium.launch()
    page = browser.new_page(viewport={"width": 1200, "height": 630})
    page.goto((ROOT / "tools/og.html").as_uri())
    page.screenshot(path=str(ROOT / "public/assets/og.jpg"), type="jpeg", quality=88)
    browser.close()
print("wrote public/assets/og.jpg")
