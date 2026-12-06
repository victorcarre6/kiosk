"""Rasterize the SVG captures of docs/screenshots/ into PNG files beside them.

The PNG files are the ones the README shows. Chromium renders each SVG at its
viewBox size; requests to the web font CDN are blocked, so the text falls back
on the system monospace font and no network is used.
"""

import re
from pathlib import Path

from playwright.sync_api import sync_playwright


OUTPUT = Path(__file__).resolve().parents[1] / "docs/screenshots"


def main():
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        for svg in sorted(OUTPUT.glob("*.svg")):
            # viewport at the viewBox size, or the SVG fills the default one
            view_box = re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svg.read_text())
            width, height = (round(float(size)) for size in view_box.groups())

            # one page per capture, offline
            page = browser.new_page(viewport={"width": width, "height": height})
            page.route("http*://**", lambda route: route.abort())
            page.goto(svg.as_uri())
            target = svg.with_suffix(".png")
            page.locator("svg").screenshot(path=str(target))
            page.close()

            # logging
            log_content = f"{target.relative_to(OUTPUT.parents[1])} ({width}x{height})"
            print(log_content)
        browser.close()


if __name__ == "__main__":
    main()
