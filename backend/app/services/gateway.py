"""Cached, single-flight, quota-aware access to the sports data provider.

Every API request and the live poller read through this gateway. When 5,000
fans have the same match open, the provider still sees one request per TTL
window: concurrent misses for the same key wait on one in-flight fetch
("single flight") and then share its result.

When the provider fails, is rate limited, or the quota is spent, the gateway
returns the last good value marked ``stale`` with the time it was fetched, so
the app can say "Last updated 14:32 – may be out of date" instead of showing
an empty screen or a misleading score.
"""

from __future__ import annotations

import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Callable, Generic, TypeVar

from ..domain.models import MatchStatus
from ..domain.timeutil import utc_now
from ..providers.base import NotSupported, ProviderError, RateLimited, SportsDataProvider
from .quota import Backoff, QuotaExceeded, QuotaGuard

T = TypeVar("T")


@dataclass(frozen=True)
class Fresh(Generic[T]):
    value: T
    fetched_at: datetime | None
    stale: bool = False
    reason: str | None = None

    def freshness(self) -> dict[str, Any]:
        from ..domain.timeutil import to_iso_utc

        return {
            "last_updated": to_iso_utc(self.fetched_at) if self.fetched_at else None,
            "stale": self.stale,
            "reason": self.reason,
        }


class Unavailable(Exception):
    """No fresh data and nothing cached to fall back on."""


@dataclass
class _Entry:
    value: Any
    fetched_at: datetime
    ttl: float


# TTLs in seconds.
TTL_LIVE = 15
TTL_TODAY = 60
TTL_UPCOMING = 600
TTL_PAST = 3600
TTL_REFERENCE = 6 * 3600


def ttl_for_status(status: MatchStatus) -> int:
    if status.is_active:
        return TTL_LIVE
    if status == MatchStatus.SCHEDULED:
        return TTL_UPCOMING // 2
    return TTL_PAST


class ProviderGateway:
    def __init__(self, provider: SportsDataProvider, quota: QuotaGuard | None = None,
                 backoff: Backoff | None = None, clock: Callable[[], datetime] = utc_now,
                 stale_after_seconds: int = 90):
        self.provider = provider
        self.quota = quota
        self.backoff = backoff or Backoff(clock=clock)
        self._clock = clock
        self.stale_after = stale_after_seconds
        self._entries: dict[str, _Entry] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self.upstream_calls = 0  # observable in tests and /health

    def _lock_for(self, key: str) -> threading.Lock:
        with self._guard:
            lock = self._locks.get(key)
            if lock is None:
                lock = self._locks[key] = threading.Lock()
            return lock

    def peek(self, key: str) -> _Entry | None:
        return self._entries.get(key)

    def put(self, key: str, value: Any, ttl: float) -> None:
        """Store a value delivered out-of-band (e.g. by a webhook)."""
        self._entries[key] = _Entry(value, self._clock(), ttl)

    def invalidate(self, key: str) -> None:
        self._entries.pop(key, None)

    def clear(self) -> None:
        self._entries.clear()

    def get(self, key: str, ttl: float, fetch: Callable[[], T], cost: int = 1) -> Fresh[T]:
        now = self._clock()
        entry = self._entries.get(key)
        if entry and (now - entry.fetched_at).total_seconds() < entry.ttl:
            return Fresh(entry.value, entry.fetched_at)

        with self._lock_for(key):
            # Another thread may have refreshed while we waited for the lock.
            now = self._clock()
            entry = self._entries.get(key)
            if entry and (now - entry.fetched_at).total_seconds() < entry.ttl:
                return Fresh(entry.value, entry.fetched_at)

            if self.backoff.is_blocked():
                return self._fallback(key, entry, "Data provider is temporarily unavailable")
            try:
                if self.quota is not None:
                    self.quota.reserve(cost)
            except QuotaExceeded as exc:
                return self._fallback(key, entry, str(exc))
            try:
                self.upstream_calls += 1
                value = fetch()
            except NotSupported:
                raise
            except RateLimited as exc:
                self.backoff.record_failure(exc.retry_after_seconds)
                return self._fallback(key, entry, "Data provider rate limit reached")
            except ProviderError as exc:
                self.backoff.record_failure()
                return self._fallback(key, entry, f"Data provider error: {exc}")
            self.backoff.record_success()
            fetched_at = self._clock()
            self._entries[key] = _Entry(value, fetched_at, ttl)
            return Fresh(value, fetched_at)

    def _fallback(self, key: str, entry: _Entry | None, reason: str) -> Fresh:
        if entry is None:
            raise Unavailable(reason)
        return Fresh(entry.value, entry.fetched_at, stale=True, reason=reason)

    def mark_age(self, fresh: Fresh[T], max_age: float | None = None) -> Fresh[T]:
        """Flag live data as stale when it is older than ``max_age`` seconds."""
        limit = self.stale_after if max_age is None else max_age
        if fresh.fetched_at is None or fresh.stale:
            return fresh
        if (self._clock() - fresh.fetched_at) > timedelta(seconds=limit):
            return Fresh(fresh.value, fresh.fetched_at, True, "Live data is older than expected")
        return fresh
