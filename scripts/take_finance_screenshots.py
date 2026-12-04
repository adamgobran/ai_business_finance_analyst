"""Save README screenshots of Mode 2 (saved snapshots only). Dev only.
Start the app with empty keys so it stays offline:
  GEMINI_API_KEY= SEC_USER_AGENT= streamlit run app/main.py --server.port 8502
then: python scripts/take_finance_screenshots.py http://localhost:8502
Fails (and saves nothing) if a screen shows an email, IP address or local path.
"""

import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = sys.argv[1] if len(sys.argv) > 1 else "http://localhost:8502"
OUT = Path(__file__).resolve().parents[1] / "docs" / "screenshots"
TABS = [("Company overview", "fin_overview"), ("Financials", "fin_financials"),
        ("Ratios", "fin_ratios"), ("Compare", "fin_compare"),
        ("Valuation (DCF)", "fin_valuation"), ("Report", "fin_report")]
PRIVATE = re.compile(r"[\w.+-]+@[\w-]+\.\w+|\b\d{1,3}(\.\d{1,3}){3}\b|[A-Za-z]:\|/Users/|/home/")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1400, "height": 1500})
        page.goto(URL)
        page.get_by_text("Company research (US, lite)").first.click()
        page.get_by_role("tab", name="Company overview").wait_for(timeout=60000)
        page.get_by_label("Search by company name or ticker").fill("WMT")
        page.get_by_role("button", name="Search").click()
        page.get_by_role("button", name="Load company").click()
        page.wait_for_timeout(3000)
        page.get_by_text("Walmart").first.wait_for(timeout=20000)
        page.get_by_label("Company shown").click()
        page.get_by_role("option", name="AAPL").click()
        page.wait_for_timeout(3000)
        # Apple is the company shown; Compare gets Apple vs Walmart (Microsoft has no snapshot).
        for label, name in TABS:
            page.get_by_role("tab", name=label, exact=True).click()
            if label == "Report":
                page.get_by_role("button", name="Build report").click()
            page.wait_for_timeout(5000)
            if label == "Compare" and not page.get_by_text("WMT").count():
                raise SystemExit("Compare does not show WMT")
            hit = PRIVATE.search(page.inner_text("body"))
            if hit:
                raise SystemExit(f"{label}: private-looking text on screen: {hit.group(0)!r}")
            page.screenshot(path=str(OUT / f"{name}.png"), full_page=True)
            print("saved", name)
        browser.close()


if __name__ == "__main__":
    main()
