"""Cost and abuse controls: a global daily question limit shared by all sessions."""

import os
import threading
from datetime import date

DEFAULT_DAILY_LIMIT = 200
DEFAULT_SESSION_LIMIT = 15


def env_int(name: str, default: int) -> int:
    """A positive integer from the environment, else `default`."""
    try:
        return max(0, int(os.environ.get(name, default)))
    except ValueError:
        return default


def is_public() -> bool:
    """True when DEMO_PUBLIC is set to 1/true/yes (shared public demo: stricter limits)."""
    return os.environ.get("DEMO_PUBLIC", "").strip().lower() in {"1", "true", "yes", "on"}


class DailyLimit:
    """Counts AI questions per calendar day (server time). Thread safe.

    ponytail: in-process counter; resets when the app restarts and is not shared across
    several app instances. Use a shared store (database) if the app is scaled out.
    """

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._day = date.today()
        self._count = 0
        self._lock = threading.Lock()

    def try_use(self) -> bool:
        """Count one question; False (and nothing counted) when today's limit is reached."""
        with self._lock:
            if date.today() != self._day:
                self._day, self._count = date.today(), 0
            if self._count >= self.limit:
                return False
            self._count += 1
            return True

    @property
    def used(self) -> int:
        """Questions counted today."""
        return self._count if date.today() == self._day else 0
