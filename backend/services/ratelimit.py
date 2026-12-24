"""In-memory sliding-window rate limiter for the web UI.

Per-process only: counters reset on restart and are not shared between workers.
The app runs a single worker, so a plain dict guarded by a lock is sufficient.
PostgreSQL / PgBouncer traffic is not affected — this is HTTP-only.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict, deque

LOGIN_LIMIT = 10
LOGIN_WINDOW = 60
API_LIMIT = 120
API_WINDOW = 60

_lock = threading.Lock()
_hits: dict[str, deque[float]] = defaultdict(deque)


def check(key: str, limit: int, window: int, now: float | None = None) -> bool:
    """Return True if the request is allowed, False if the limit is exceeded."""
    if now is None:
        now = time.monotonic()
    cutoff = now - window
    with _lock:
        bucket = _hits[key]
        while bucket and bucket[0] <= cutoff:
            bucket.popleft()
        if len(bucket) >= limit:
            return False
        bucket.append(now)
        return True


def reset() -> None:
    """Clear all counters (used by tests)."""
    with _lock:
        _hits.clear()
