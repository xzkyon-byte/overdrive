"""In-memory sliding-window throttle for login / bootstrap attempts.

Single-process only by design: the console runs one ``ThreadingHTTPServer``.
If the app is ever served by several workers, move the counters into a shared
store before trusting them.
"""
from __future__ import annotations

import threading
import time

_MAX_KEYS = 4096


class LoginThrottle:
    """Count failures per key; block once ``limit`` failures happen inside ``window`` seconds."""

    def __init__(self, limit: int = 10, window: int = 15 * 60) -> None:
        self.limit = max(1, int(limit))
        self.window = max(1, int(window))
        self._failures: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        cutoff = now - self.window
        items = [t for t in self._failures.get(key, []) if t > cutoff]
        if items:
            self._failures[key] = items
        else:
            self._failures.pop(key, None)
        return items

    def retry_after(self, key: str) -> int:
        """Seconds the caller must wait before trying again; ``0`` means allowed."""
        now = time.monotonic()
        with self._lock:
            recent = self._recent(key, now)
            if len(recent) < self.limit:
                return 0
            return max(1, int(recent[0] + self.window - now) + 1)

    def fail(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            recent = self._recent(key, now)
            recent.append(now)
            self._failures[key] = recent
            if len(self._failures) > _MAX_KEYS:
                for stale in list(self._failures)[: len(self._failures) - _MAX_KEYS]:
                    self._failures.pop(stale, None)

    def reset(self, key: str) -> None:
        with self._lock:
            self._failures.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._failures.clear()
