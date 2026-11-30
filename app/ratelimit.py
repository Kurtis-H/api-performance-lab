"""Per-API-key token bucket (OWASP API4: unrestricted resource consumption)."""

from __future__ import annotations

import math
import threading
import time
from collections.abc import Callable


class RateLimiter:
    def __init__(
        self,
        per_minute: int,
        clock: Callable[[], float] = time.monotonic,
        *,
        window_seconds: float = 60.0,
    ) -> None:
        """At most `per_minute` at once, refilled evenly over `window_seconds`
        (a minute unless set, so the name holds for the default)."""
        self.capacity = per_minute
        self.refill_per_second = per_minute / window_seconds
        self._clock = clock
        self._buckets: dict[str, tuple[float, float]] = {}
        self._lock = threading.Lock()
        # Keys are forgotten once their bucket has refilled (see _sweep), so the
        # table holds only keys that are limited right now, however many
        # different keys (emails, addresses) have been seen.
        self._sweep_at = 1024

    @property
    def enabled(self) -> bool:
        return self.capacity > 0

    def check(self, key: str) -> float | None:
        """Take a token. Returns None if allowed, else seconds until a token frees up."""
        if not self.enabled:
            return None
        now = self._clock()
        with self._lock:
            tokens, last = self._buckets.get(key, (float(self.capacity), now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill_per_second)
            if len(self._buckets) >= self._sweep_at:
                self._sweep(now)
            if tokens >= 1:
                self._buckets[key] = (tokens - 1, now)
                return None
            self._buckets[key] = (tokens, now)
            return (1 - tokens) / self.refill_per_second

    def give_back(self, key: str) -> None:
        """Return a token taken by check(), for an attempt that turned out not
        to count: take one when an attempt starts, give it back unless it fails.
        Unlike counting failures after the fact, this bounds attempts that are
        in flight at once, not only the ones already finished."""
        if not self.enabled:
            return
        now = self._clock()
        with self._lock:
            tokens, last = self._buckets.get(key, (float(self.capacity), now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill_per_second)
            self._buckets[key] = (min(self.capacity, tokens + 1), now)

    def _sweep(self, now: float) -> None:
        """Drop every key whose bucket has refilled: a full bucket is the same as
        no bucket. Called with the lock held, when the table reaches _sweep_at.
        If most keys are still limited, the next sweep waits until the table
        has doubled, so sweeping stays cheap on average."""
        self._buckets = {
            key: (tokens, last)
            for key, (tokens, last) in self._buckets.items()
            if tokens + (now - last) * self.refill_per_second < self.capacity
        }
        self._sweep_at = max(1024, 2 * len(self._buckets))

    def __len__(self) -> int:
        """How many keys are tracked (for tests and monitoring)."""
        with self._lock:
            return len(self._buckets)

    def peek(self, key: str) -> float | None:
        """Like check(), but takes no token: is this key out of tokens right now?"""
        if not self.enabled:
            return None
        now = self._clock()
        with self._lock:
            tokens, last = self._buckets.get(key, (float(self.capacity), now))
            tokens = min(self.capacity, tokens + (now - last) * self.refill_per_second)
            return None if tokens >= 1 else (1 - tokens) / self.refill_per_second

    @staticmethod
    def retry_after_header(seconds: float) -> str:
        return str(max(1, math.ceil(seconds)))
