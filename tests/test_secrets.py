"""Fail if any file that git would commit looks like it contains an API key or secret."""

import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PATTERNS = {
    "Google API key": re.compile(r"AIza[0-9A-Za-z_\-]{35}"),
    "OpenAI-style key": re.compile(r"\bsk-[A-Za-z0-9_\-]{20,}"),
    "GitHub token": re.compile(r"\bgh[pousr]_[A-Za-z0-9]{30,}"),
    "AWS access key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Assigned secret": re.compile(
        r"""(?i)\b\w*(?:api_?key|secret|token|password)\w*\s*[:=]\s*["']?[A-Za-z0-9_\-]{24,}"""),
}


def repo_files() -> list[Path]:
    """Tracked files plus new files git would add (ignored files such as .env excluded)."""
    out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    return [ROOT / line for line in out.splitlines() if (ROOT / line).is_file()]


def test_no_secrets_in_repository() -> None:
    files = repo_files()
    assert files and not any(f.name == ".env" for f in files)
    hits = []
    for path in files:
        text = path.read_bytes().decode("utf-8", errors="ignore")
        hits += [f"{path.relative_to(ROOT)}: {name}" for name, pat in PATTERNS.items()
                 if pat.search(text)]
    assert not hits, f"Possible secrets found (values not shown): {hits}"
