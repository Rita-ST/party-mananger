"""Rate limiting: max N requests per IP address per time window.

LESSON (security): our tokens are already impossible to guess, but a bot
could still hammer the server with thousands of requests a second
(guessing, spam, or just slowing the site down for real guests).
A rate limiter says: "you, slow down" -> HTTP 429 Too Many Requests.

This simple version lives in memory (resets on restart, one server only).
Big sites use Redis or let a proxy like Cloudflare/nginx do it.
"""
from __future__ import annotations

import time
from collections import defaultdict, deque


class RateLimiter:
    def __init__(self, max_requests: int = 30, window_seconds: float = 60) -> None:
        self.max_requests = max_requests
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def allow(self, key: str) -> bool:
        now = time.monotonic()
        hits = self._hits[key]
        while hits and now - hits[0] > self.window:  # forget old requests
            hits.popleft()
        if len(hits) >= self.max_requests:
            return False
        hits.append(now)
        return True
