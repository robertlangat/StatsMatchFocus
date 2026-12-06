"""Shared caching, single-flight, quota, backoff and stale data."""

import random
import threading
import time
from datetime import datetime

import pytest

from app.domain.timeutil import UTC
from app.providers.base import ProviderError, RateLimited
from app.services.gateway import ProviderGateway, Unavailable
from app.services.quota import Backoff, QuotaExceeded, QuotaGuard


class Clock:
    def __init__(self):
        self.t = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)

    def __call__(self):
        return self.t

    def tick(self, s):
        from datetime import timedelta

        self.t += timedelta(seconds=s)


def gateway(clock, quota=None):
    return ProviderGateway(provider=None, quota=quota,
                           backoff=Backoff(clock=clock, rng=random.Random(1)), clock=clock)


def test_many_concurrent_readers_share_one_upstream_call():
    clock = Clock()
    gw = gateway(clock)
    calls = []

    def slow_fetch():
        calls.append(1)
        time.sleep(0.05)
        return {"score": "1-0"}

    results = []
    threads = [threading.Thread(target=lambda: results.append(gw.get("snapshot:m1", 15, slow_fetch)))
               for _ in range(25)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(calls) == 1
    assert len(results) == 25 and all(r.value == {"score": "1-0"} for r in results)


def test_ttl_expiry_triggers_one_refresh():
    clock = Clock()
    gw = gateway(clock)
    n = iter(range(100))
    assert gw.get("k", 15, lambda: next(n)).value == 0
    clock.tick(10)
    assert gw.get("k", 15, lambda: next(n)).value == 0
    clock.tick(6)
    assert gw.get("k", 15, lambda: next(n)).value == 1


def test_provider_failure_serves_last_good_value_marked_stale():
    clock = Clock()
    gw = gateway(clock)
    gw.get("k", 15, lambda: "2-1")
    first_time = clock()
    clock.tick(20)

    def boom():
        raise ProviderError("timeout")

    fresh = gw.get("k", 15, boom)
    assert fresh.value == "2-1" and fresh.stale
    assert fresh.fetched_at == first_time
    assert fresh.freshness()["last_updated"] == "2026-12-06T12:00:00Z"
    assert "timeout" in fresh.reason


def test_backoff_stops_hammering_a_failing_provider():
    clock = Clock()
    gw = gateway(clock)
    gw.get("k", 1, lambda: "ok")
    calls = []

    def boom():
        calls.append(1)
        raise ProviderError("500")

    clock.tick(2)
    gw.get("k", 1, boom)
    for _ in range(10):  # still inside the backoff window
        assert gw.get("k", 1, boom).stale
    assert len(calls) == 1
    clock.tick(400)
    gw.get("k", 1, lambda: "recovered")
    assert gw.get("k", 1, boom).value == "recovered"


def test_rate_limit_respects_retry_after():
    clock = Clock()
    b = Backoff(clock=clock, rng=random.Random(0))
    assert b.record_failure(retry_after=120) >= 120
    assert b.is_blocked()
    b2 = Backoff(base_seconds=2, max_seconds=60, clock=clock, rng=random.Random(0))
    delays = [b2.record_failure() for _ in range(10)]
    assert delays[0] < delays[3] and max(delays) <= 60 * 1.2


def test_rate_limited_provider_falls_back_to_cache():
    clock = Clock()
    gw = gateway(clock)
    gw.get("k", 1, lambda: "cached")
    clock.tick(2)

    def limited():
        raise RateLimited("429", 30)

    assert gw.get("k", 1, limited).stale


def test_no_cache_and_failure_is_unavailable_not_empty():
    clock = Clock()
    gw = gateway(clock)

    def boom():
        raise ProviderError("down")

    with pytest.raises(Unavailable):
        gw.get("k", 15, boom)


def test_quota_guard_daily_and_minute_limits():
    clock = Clock()
    q = QuotaGuard(daily_limit=100, per_minute_limit=3, safety_margin=0.05, clock=clock)
    for _ in range(3):
        q.reserve()
    with pytest.raises(QuotaExceeded):
        q.reserve()
    clock.tick(61)
    q.reserve()
    q.observe_remaining(6)  # provider says almost nothing left today
    clock.tick(61)
    with pytest.raises(QuotaExceeded):
        q.reserve(2)  # would dip into the 5% reserve


def test_quota_exhaustion_serves_stale_instead_of_calling():
    clock = Clock()
    q = QuotaGuard(daily_limit=2, per_minute_limit=10, safety_margin=0, clock=clock)
    gw = gateway(clock, quota=q)
    gw.get("a", 1, lambda: "A")
    gw.get("b", 1, lambda: "B")
    clock.tick(5)
    fresh = gw.get("a", 1, lambda: pytest.fail("must not call upstream"))
    assert fresh.stale and "quota" in fresh.reason.lower()


def test_live_data_older_than_threshold_is_flagged():
    clock = Clock()
    gw = gateway(clock)
    fresh = gw.get("k", 999, lambda: "x")
    clock.tick(120)
    aged = gw.mark_age(fresh, max_age=90)
    assert aged.stale and aged.reason
