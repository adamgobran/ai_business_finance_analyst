"""Save README screenshots of the main tabs. Dev only: pip install -r requirements-dev.txt,
then `playwright install chromium`, start the app, and run `python scripts/take_screenshots.py URL`.
"""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8501"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
TABS = ["Overview", "KPIs", "Anomalies", "Forecast", "Dashboard", "Ask your data"]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1900})
        page.goto(URL)
        page.get_by_role("tab", name="Overview").wait_for(timeout=60000)
        for tab in TABS:
            page.get_by_role("tab", name=tab, exact=True).click()
            if tab == "Ask your data":
                page.get_by_role("button").filter(has_text="?").first.click()
            page.wait_for_timeout(5000)
            name = tab.lower().replace(" ", "_")
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            print("saved", name)
        browser.close()


if __name__ == "__main__":
    main()
