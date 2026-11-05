"""Small in-memory sliding-window limiter (one process). Use Redis when running more than one instance."""
from __future__ import annotations

import threading
import time
from collections import defaultdict, deque
from typing import Callable

from fastapi import HTTPException


class RateLimiter:
    def __init__(self, limit: int, window_s: float, clock: Callable[[], float] = time.monotonic):
        self.limit, self.window, self.clock = limit, window_s, clock
        self.hits: dict = defaultdict(deque)
        self.lock = threading.Lock()

    def check(self, key: str) -> None:
        now = self.clock()
        with self.lock:
            q = self.hits[key]
            while q and q[0] <= now - self.window:
                q.popleft()
            if len(q) >= self.limit:
                retry = int(q[0] + self.window - now) + 1
                raise HTTPException(status_code=429, detail="too many requests, try again later",
                                    headers={"Retry-After": str(retry)})
            q.append(now)
