"""Per-user cooldowns to stop button spam.

Spamming Join/Leave is the most common way people mess with queue bots: it
floods the channel with updates and can push the bot into Discord's own rate
limits. This is a small sliding-window limiter kept in memory.
"""

from __future__ import annotations

import time
from collections import defaultdict, deque
from collections.abc import Callable


class RateLimiter:
    def __init__(
        self,
        max_actions: int,
        per_seconds: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if max_actions < 1 or per_seconds <= 0:
            raise ValueError("max_actions must be >= 1 and per_seconds > 0")
        self.max_actions = max_actions
        self.per_seconds = per_seconds
        self._clock = clock
        self._hits: dict[int, deque[float]] = defaultdict(deque)

    def check(self, user_id: int) -> float:
        """Record an action. Returns 0 if allowed, else seconds until allowed."""
        now = self._clock()
        hits = self._hits[user_id]
        while hits and now - hits[0] >= self.per_seconds:
            hits.popleft()

        if len(hits) >= self.max_actions:
            return round(self.per_seconds - (now - hits[0]), 1)

        hits.append(now)
        return 0.0
