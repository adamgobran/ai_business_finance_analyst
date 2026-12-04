"""Record the captioned demo video (docs/demo/demo.mp4 and demo.gif). Dev only.

Needs requirements-dev.txt, `playwright install chromium` and ffmpeg on PATH.
Run: python scripts/record_demo.py
It starts the app itself in public demo mode (no API key, no SEC contact, .env ignored), so it
uses the sample datasets and saved company snapshots. Before and after every scene it checks
the visible page text for an email, IP address, local path or key, and aborts if one shows.
"""

# ruff: noqa: E501  (long caption and JS strings read better on one line)
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import Page, sync_playwright

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "demo"
PORT = 8509
URL = f"http://localhost:{PORT}"
PRIVATE = re.compile(
    r"[\w.+-]+@[\w-]+\.\w+|\b\d{1,3}(\.\d{1,3}){3}\b|[A-Za-z]:\\|/Users/|/home/|"
    r"AIza[\w-]{10,}|sk-[\w-]{16,}|api[_-]?key\s*[:=]", re.I)
CAPTION_JS = """(text) => {
  let bar = document.getElementById('demo-caption');
  if (!bar) {
    bar = document.createElement('div'); bar.id = 'demo-caption';
    bar.style.cssText = 'position:fixed;left:0;right:0;bottom:0;z-index:2147483647;' +
      'background:rgba(15,23,42,.94);color:#fff;font:600 22px/1.35 Segoe UI,Arial,sans-serif;' +
      'padding:14px 28px;text-align:center;min-height:52px;';
    document.body.appendChild(bar);
  }
  bar.textContent = text;
}"""
TITLE_JS = """() => {
  const d = document.createElement('div'); d.id = 'demo-title';
  d.style.cssText = 'position:fixed;inset:0;z-index:2147483646;background:#0f172a;color:#fff;' +
    'display:flex;flex-direction:column;align-items:center;justify-content:center;' +
    'font-family:Segoe UI,Arial,sans-serif;text-align:center;padding:0 80px 60px;';
  d.innerHTML = '<div style="font-size:48px;font-weight:700">AI Business and Finance Analyst</div>' +
    '<div style="font-size:30px;margin-top:28px;color:#93c5fd">The AI never calculates numbers.</div>' +
    '<div style="font-size:24px;margin-top:18px;color:#cbd5e1">Python, pandas and SQL compute. ' +
    'The AI only writes the question as SQL and explains the checked result.</div>';
  document.body.appendChild(d);
}"""


def caption(page: Page, text: str) -> None:
    page.evaluate(CAPTION_JS, text)


def check_private(page: Page, where: str) -> None:
    """Abort when anything private-looking is visible."""
    hit = PRIVATE.search(page.inner_text("body"))
    if hit:
        raise SystemExit(f"ABORT {where}: private-looking text on screen: {hit.group(0)!r}")


def scene(page: Page, text: str, name: str, wait_ms: int = 4500) -> None:
    """Show a caption, check privacy, hold so it can be read, check again."""
    caption(page, text)
    check_private(page, f"{name} (start)")
    page.wait_for_timeout(wait_ms)
    check_private(page, f"{name} (end)")


def tab(page: Page, label: str) -> None:
    page.get_by_role("tab", name=label, exact=True).click()
    page.wait_for_timeout(2500)


def scroll_to(page: Page, locator, block: str = "start") -> None:
    locator.scroll_into_view_if_needed()
    locator.evaluate(f"e => e.scrollIntoView({{block: '{block}', behavior: 'smooth'}})")
    page.wait_for_timeout(1200)


def wait_for_app() -> None:
    for _ in range(60):
        try:
            urllib.request.urlopen(URL, timeout=2)
            return
        except OSError:
            time.sleep(1)
    raise SystemExit("App did not start")


def record(page: Page, t0: float) -> float:
    """Play all scenes. Returns the seconds of blank page loading to cut from the video start."""
    page.goto(URL)
    page.get_by_role("tab", name="Overview").wait_for(timeout=60000)
    page.evaluate(TITLE_JS)
    trim = max(0.0, time.time() - t0 - 0.3)
    scene(page, "Scene 1: the LLM never calculates. Code computes, SQL is shown, results are checked.",
          "title", 7000)
    page.evaluate("document.getElementById('demo-title').remove()")

    scene(page, "Scene 2: Overview of a synthetic retail sales dataset", "overview", 5000)
    tab(page, "Cleaning report")
    scene(page, "Cleaning report: every fix to the raw data is listed, nothing is hidden", "cleaning", 6000)

    tab(page, "KPIs")
    scene(page, "Scene 3: KPIs are computed with pandas and verified with SQL", "kpis", 4500)
    page.get_by_text("How is this calculated?").first.click()
    page.wait_for_timeout(1500)
    scroll_to(page, page.get_by_text("Checked: this SQL gives the same value").first, "center")
    scene(page, "The SQL is shown, and a green check says DuckDB gives the same value", "kpi sql", 7000)

    tab(page, "Anomalies")
    scene(page, "Scene 4: Anomalies are found with statistics, each with an explanation", "anomalies", 6000)
    tab(page, "Forecast")
    scene(page, "Forecast: a statistical model with an honest range, not a promise", "forecast", 6500)

    tab(page, "Ask your data")
    scene(page, "Scene 5: Ask your data. Demo mode: no API key, preset questions only", "ask", 4500)
    page.get_by_role("button").filter(has_text="?").first.click()
    page.get_by_text("Answer:").first.wait_for(timeout=30000)
    scene(page, "The answer comes from a verified SQL result", "answer", 5000)
    page.get_by_text("SQL and checks").first.click()
    page.wait_for_timeout(1000)
    scroll_to(page, page.get_by_text("Grounding check").first, "center")
    scene(page, "SQL guard and grounding check: in demo mode code writes the summary; with AI, every number is checked",
          "ask sql", 8000)

    page.evaluate("window.scrollTo(0, 0)")
    page.get_by_text("Company research (US, lite)").first.click()
    page.get_by_role("tab", name="Company overview").wait_for(timeout=60000)
    page.wait_for_timeout(2500)
    page.evaluate("document.querySelector('section.stMain, [data-testid=stMain]').scrollTo(0, 0)")
    scene(page, "Scene 6: Company research. Apple, from a saved SEC snapshot (research, not advice)",
          "company", 6500)
    tab(page, "Financials")
    scene(page, "Financials: every number has its source, filing date and form", "financials", 6500)
    tab(page, "Ratios")
    scene(page, "Ratios are computed by code; missing data stays missing", "ratios", 6500)
    tab(page, "Valuation (DCF)")
    scroll_to(page, page.get_by_text("Sensitivity: value per share").first, "start")
    scene(page, "DCF sensitivity table: illustrative only, never a price target", "dcf", 8000)

    page.evaluate(TITLE_JS)
    page.evaluate("""() => { const d = document.getElementById('demo-title');
      d.innerHTML = '<div style="font-size:44px;font-weight:700">Thank you</div>' +
        '<div style="font-size:30px;margin-top:28px;color:#93c5fd">Repository: ' +
        'ai_business_finance_analyst</div>'; }""")
    scene(page, "", "closing", 6000)
    return trim


def convert(webm: Path, trim: float) -> None:
    ff = shutil.which("ffmpeg")
    if not ff:
        print("ffmpeg not found: kept the webm, skipped mp4 and gif")
        return
    mp4, gif = OUT / "demo.mp4", OUT / "demo.gif"
    subprocess.run([ff, "-y", "-ss", f"{trim:.2f}", "-i", str(webm), "-c:v", "libx264", "-crf", "26", "-pix_fmt",
                    "yuv420p", "-movflags", "+faststart", str(mp4)], check=True)
    for fps, width in ((8, 800), (6, 720), (5, 640), (4, 560)):
        vf = (f"fps={fps},scale={width}:-1:flags=lanczos,split[a][b];"
              "[a]palettegen=max_colors=96[p];[b][p]paletteuse=dither=none")
        subprocess.run([ff, "-y", "-ss", f"{trim:.2f}", "-i", str(webm), "-vf", vf, str(gif)], check=True)
        if gif.stat().st_size < 9.5 * 1024 * 1024:
            break
    else:
        gif.unlink()
        print("gif stayed over 10 MB: skipped")
    webm.unlink()


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    env = {**os.environ, "DEMO_PUBLIC": "1", "GEMINI_API_KEY": "", "SEC_USER_AGENT": ""}
    app = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", "app/main.py", "--server.port", str(PORT),
         "--server.headless", "true", "--browser.gatherUsageStats", "false"],
        cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        wait_for_app()
        tmp = OUT / "_raw"
        with sync_playwright() as p:
            browser = p.chromium.launch()
            ctx = browser.new_context(viewport={"width": 1280, "height": 720},
                                      record_video_dir=str(tmp),
                                      record_video_size={"width": 1280, "height": 720})
            t0 = time.time()
            page = ctx.new_page()
            try:
                trim = record(page, t0)
            finally:
                ctx.close()
                browser.close()
        webm = next(tmp.glob("*.webm"))
        final = OUT / "demo.webm"
        shutil.move(webm, final)
        shutil.rmtree(tmp)
        convert(final, trim)
    finally:
        app.terminate()


if __name__ == "__main__":
    main()
