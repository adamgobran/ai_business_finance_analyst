"""Run the golden questions through the real LLM and report accuracy (on demand only).

Usage:  python scripts/eval_nlq.py [--pause 6] [--limit N]
Needs GEMINI_API_KEY in .env. Each question uses 2 or 3 LLM calls; calls are spaced by --pause
seconds to stay inside free-tier rate limits. Writes docs/evaluation.md.
"""

import argparse
import sys
import time
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from dotenv import load_dotenv  # noqa: E402

from analyst.cleaning import clean  # noqa: E402
from analyst.llm import LLMError  # noqa: E402
from analyst.llm.gemini import GeminiProvider  # noqa: E402
from analyst.loader import load_path  # noqa: E402
from analyst.nlq import answer_question, schema_description  # noqa: E402
from analyst.profiling import profile  # noqa: E402
from analyst.store import DataStore  # noqa: E402
from golden_questions import UNANSWERABLE, load, matches  # noqa: E402

DATASETS = ["retail_sales.csv", "saas_subscriptions.csv"]


class Paced:
    """Wraps a provider: waits `pause` seconds before every call and counts calls."""

    def __init__(self, inner: GeminiProvider, pause: float) -> None:
        self.inner, self.pause, self.calls, self.name = inner, pause, 0, inner.name

    def generate(self, system: str, prompt: str) -> str:
        time.sleep(self.pause)
        self.calls += 1
        return self.inner.generate(system, prompt)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--pause", type=float, default=6.0, help="seconds between LLM calls")
    parser.add_argument("--limit", type=int, default=0, help="questions per dataset (0 = all)")
    args = parser.parse_args()
    load_dotenv(ROOT / ".env")
    try:
        provider = Paced(GeminiProvider(), args.pause)
    except LLMError as exc:
        sys.exit(str(exc))
    rows, stopped = [], ""
    for name in DATASETS:
        df, _ = clean(load_path(ROOT / "data" / "sample" / name).df)
        store, schema = DataStore(df), schema_description(df, profile(df))
        for g in load(name)[:args.limit or None]:
            ans = answer_question(g.question, store, schema, provider)
            if ans.rate_limited:
                stopped = f"Stopped early: rate limit reached at '{g.question}'."
                break
            expected = g.expected(df)
            ok = ans.unanswerable if expected == UNANSWERABLE else matches(ans.result, expected)
            rows.append((name, g.question, ok, ans))
            print(f"{'PASS' if ok else 'FAIL'}  {name}: {g.question}", flush=True)
        if stopped:
            break
    report = build_report(rows, provider, stopped, args.pause)
    (ROOT / "docs" / "evaluation.md").write_text(report, encoding="utf-8")
    print(report)


def build_report(rows: list, provider: Paced, stopped: str, pause: float) -> str:
    """Markdown summary: accuracy per dataset, grounding failures, failed questions."""
    total = len(rows)
    correct = sum(ok for _, _, ok, _ in rows)
    grounding = sum(a.grounded is False for *_, a in rows)
    checked = sum(a.grounded is not None for *_, a in rows)
    lines = [
        "# Natural-language question evaluation", "",
        f"Run on {date.today():%Y-%m-%d} with **{provider.name}**, {provider.calls} LLM calls, "
        f"{pause:g} s pause between calls. Script: `python scripts/eval_nlq.py`.", "",
        "Golden questions live in `tests/golden_questions/`; expected answers are computed with "
        "pandas, and a test checks that each reference SQL gives the same answer. A question "
        "counts as correct when the result table contains the expected answer (matching rules "
        "in `tests/golden_questions/__init__.py`), or, for unanswerable questions, when the "
        "model refuses instead of writing a query.", "",
        "| Dataset | Correct | Questions | Accuracy |", "|---|---|---|---|"]
    for name in DATASETS:
        part = [ok for n, _, ok, _ in rows if n == name]
        if part:
            lines.append(f"| {name} | {sum(part)} | {len(part)} | "
                         f"{100 * sum(part) / len(part):.0f}% |")
    if total:
        lines.append(f"| **All** | **{correct}** | **{total}** | "
                     f"**{100 * correct / total:.0f}%** |")
    lines += ["", f"Grounding check failures: **{grounding}** of {checked} AI explanations "
                  "(each failure was replaced by a summary written by code).", ""]
    if stopped:
        lines += [stopped, ""]
    failed = [(n, q, a) for n, q, ok, a in rows if not ok]
    lines += ["## Failed questions", ""] + ([
        f"- `{n}`: {q}  \n  {('SQL: `' + ' '.join(a.sql.split()) + '`') if a.sql else ''}"
        f"{' ' + a.error if a.error else ''}" for n, q, a in failed] or ["None."])
    lines += ["", "Results depend on the model and can change between runs.", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    main()
