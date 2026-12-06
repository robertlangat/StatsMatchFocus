"""Request budgeting and exponential backoff for an upstream provider."""

from __future__ import annotations

import random
import threading
from collections import deque
from datetime import datetime, timedelta
from typing import Callable

from ..domain.timeutil import utc_now


class QuotaExceeded(Exception):
    pass


class QuotaGuard:
    """Keeps provider calls inside the plan's daily and per-minute limits.

    ``reserve`` leaves ``safety_margin`` of the daily budget unused so that a
    manual check or a webhook-triggered fetch still has room at the end of the
    day. Remaining counts reported by the provider (response headers) take
    precedence over the local count when they are lower.
    """

    def __init__(self, daily_limit: int, per_minute_limit: int, safety_margin: float = 0.05,
                 clock: Callable[[], datetime] = utc_now):
        self.daily_limit = daily_limit
        self.per_minute_limit = per_minute_limit
        self.safety_margin = safety_margin
        self._clock = clock
        self._lock = threading.Lock()
        self._day = clock().date()
        self._used_today = 0
        self._provider_remaining_day: int | None = None
        self._minute_window: deque[datetime] = deque()

    def _roll(self, now: datetime) -> None:
        if now.date() != self._day:
            self._day, self._used_today, self._provider_remaining_day = now.date(), 0, None
        while self._minute_window and now - self._minute_window[0] >= timedelta(minutes=1):
            self._minute_window.popleft()

    def remaining_today(self) -> int:
        with self._lock:
            self._roll(self._clock())
            local = self.daily_limit - self._used_today
            if self._provider_remaining_day is not None:
                return min(local, self._provider_remaining_day)
            return local

    def reserve(self, cost: int = 1) -> None:
        with self._lock:
            now = self._clock()
            self._roll(now)
            reserve = int(self.daily_limit * self.safety_margin)
            remaining = self.daily_limit - self._used_today
            if self._provider_remaining_day is not None:
                remaining = min(remaining, self._provider_remaining_day)
            if remaining - cost < reserve:
                raise QuotaExceeded("Daily provider quota reached")
            if len(self._minute_window) + cost > self.per_minute_limit:
                raise QuotaExceeded("Per-minute provider limit reached")
            self._used_today += cost
            if self._provider_remaining_day is not None:
                self._provider_remaining_day -= cost
            for _ in range(cost):
                self._minute_window.append(now)

    def observe_remaining(self, remaining_day: int | None) -> None:
        if remaining_day is None:
            return
        with self._lock:
            self._provider_remaining_day = remaining_day


class Backoff:
    """Exponential backoff with jitter, shared by every caller of a provider."""

    def __init__(self, base_seconds: float = 2.0, max_seconds: float = 300.0,
                 clock: Callable[[], datetime] = utc_now, rng: random.Random | None = None):
        self.base = base_seconds
        self.max = max_seconds
        self._clock = clock
        self._rng = rng or random.Random()
        self._lock = threading.Lock()
        self.failures = 0
        self.blocked_until: datetime | None = None

    def is_blocked(self) -> bool:
        with self._lock:
            return self.blocked_until is not None and self._clock() < self.blocked_until

    def record_success(self) -> None:
        with self._lock:
            self.failures, self.blocked_until = 0, None

    def record_failure(self, retry_after: float | None = None) -> float:
        with self._lock:
            self.failures += 1
            delay = min(self.max, self.base * (2 ** (self.failures - 1)))
            delay *= self._rng.uniform(0.8, 1.2)
            if retry_after is not None:
                delay = max(delay, retry_after)
            self.blocked_until = self._clock() + timedelta(seconds=delay)
            return delay
