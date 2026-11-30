"""A simple in-memory rate limit (sliding window), for sign-in, sign-up, and invites.

Good for one API process, which is what runs locally and on the first testing
server. With several workers or servers it moves to Postgres or Redis.
"""

import math
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, status


class RateLimiter:
    # Every limit is multiplied by this (settings.rate_limit_scale): 10 in local
    # development, where the browser checks sign in many times from one address.
    scale: float = 1.0

    def __init__(self, limit: int, window_seconds: int) -> None:
        self.limit = limit
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str) -> None:
        """Count one attempt for `key`; raise 429 if it's over the limit."""
        now = time.monotonic()
        with self._lock:
            hits = self._hits[key]
            while hits and hits[0] <= now - self.window:
                hits.popleft()
            if len(hits) >= self.limit * self.scale:
                retry = math.ceil(hits[0] + self.window - now)
                minutes = max(1, math.ceil(retry / 60))
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Too many tries. Wait {minutes} minute{'s' if minutes > 1 else ''} "
                    "and try again.",
                    headers={"Retry-After": str(retry)},
                )
            hits.append(now)

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


# Per network address, and per username or email (so spreading guesses over
# many addresses doesn't help either).
signin_by_ip = RateLimiter(limit=20, window_seconds=15 * 60)
signin_by_login = RateLimiter(limit=10, window_seconds=15 * 60)
signup_by_ip = RateLimiter(limit=10, window_seconds=60 * 60)
# Opening invite links: plenty for people, too few to guess codes.
invites_by_ip = RateLimiter(limit=60, window_seconds=15 * 60)

# Looking people up by username to invite them: per account, so nobody can
# list everyone's names.
lookups_by_account = RateLimiter(limit=60, window_seconds=15 * 60)

ALL = (signin_by_ip, signin_by_login, signup_by_ip, invites_by_ip, lookups_by_account)
