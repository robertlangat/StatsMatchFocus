"""Ingest path shared by the live poller, webhooks and on-demand reads.

provider snapshot -> reconcile against stored state -> save -> plan alerts ->
dispatch (deduplicated) -> refresh the shared cache for readers.
"""

from __future__ import annotations

import logging
import threading
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Callable

from ..domain.match_state import Snapshot, reconcile
from ..domain.models import Match, MatchEvent, MatchStatus
from ..domain.timeutil import utc_now
from ..store.base import Store
from .gateway import TTL_LIVE, Fresh, ProviderGateway, ttl_for_status
from .notifications import MatchNames, NotificationDispatcher, plan_alerts

log = logging.getLogger(__name__)


@dataclass
class IngestReport:
    match_id: str
    first_seen: bool = False
    ignored_as_stale: bool = False
    changes: int = 0
    duplicates_ignored: int = 0
    score_corrected: bool = False
    alerts_planned: int = 0
    pushes_sent: int = 0
    pushes_deduplicated: int = 0


def snapshot_key(match_id: str) -> str:
    return f"snapshot:{match_id}"


class MatchPipeline:
    def __init__(self, gateway: ProviderGateway, store: Store, dispatcher: NotificationDispatcher,
                 names: Callable[[Match], MatchNames]):
        self.gateway = gateway
        self.store = store
        self.dispatcher = dispatcher
        self.names = names
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def _lock(self, match_id: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(match_id, threading.Lock())

    def ingest(self, snapshot: Snapshot) -> IngestReport:
        mid = snapshot.match.id
        with self._lock(mid):  # one writer per match keeps reconcile linear
            previous, previous_events = self.store.get_match_state(mid)
            result = reconcile(previous, previous_events, snapshot)
            report = IngestReport(mid, first_seen=previous is None,
                                  ignored_as_stale=result.ignored_as_stale,
                                  changes=len(result.changes),
                                  duplicates_ignored=result.duplicates_ignored,
                                  score_corrected=result.score_corrected)
            if result.ignored_as_stale:
                return report
            if previous is None or result.has_changes or result.match != previous:
                self.store.save_match_state(result.match, result.events)
            alerts = plan_alerts(result, self.names(result.match))
            report.alerts_planned = len(alerts)
            if alerts:
                dispatch = self.dispatcher.dispatch(result.match, alerts)
                report.pushes_sent = dispatch.sent
                report.pushes_deduplicated = dispatch.duplicates
            self.gateway.put(snapshot_key(mid), Snapshot(result.match, result.events),
                             ttl_for_status(result.match.status))
            return report

    def current(self, match_id: str) -> Fresh[tuple[Match, list[MatchEvent]]]:
        """Reconciled state for reads, refreshing from the provider if due."""
        stored, _ = self.store.get_match_state(match_id)
        ttl = ttl_for_status(stored.status) if stored else TTL_LIVE
        fresh = self.gateway.get(snapshot_key(match_id), ttl,
                                 lambda: self.gateway.provider.match_snapshot(match_id))
        if not fresh.stale:
            self.ingest(fresh.value)
        match, events = self.store.get_match_state(match_id)
        if match is None:
            match, events = fresh.value.match, fresh.value.events
        if match.status.is_active:
            fresh = self.gateway.mark_age(fresh)
        return Fresh((match, events), fresh.fetched_at, fresh.stale, fresh.reason)


class LiveRefresher:
    """Polls in-progress matches efficiently.

    Each tick makes one "all live matches" call (shared by every user), plus a
    single follow-up per match that just left the live list so its final
    whistle is captured. Matches about to start are picked up from the shared
    fixtures cache.
    """

    def __init__(self, pipeline: MatchPipeline, gateway: ProviderGateway,
                 clock: Callable[[], datetime] = utc_now, interval_seconds: int = 15):
        self.pipeline = pipeline
        self.gateway = gateway
        self.clock = clock
        self.interval = interval_seconds
        self._watched: set[str] = set()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.last_tick: datetime | None = None
        self.last_error: str | None = None

    def tick(self) -> list[IngestReport]:
        reports: list[IngestReport] = []
        provider = self.gateway.provider
        try:
            live = self.gateway.get("live-snapshots", TTL_LIVE, provider.live_snapshots)
        except Exception as exc:  # Unavailable and nothing cached
            self.last_error = str(exc)
            return reports
        live_ids = set()
        if not live.stale:
            for snap in live.value:
                live_ids.add(snap.match.id)
                reports.append(self.pipeline.ingest(snap))
        # Matches that were live last tick but have dropped off the list have
        # probably finished: fetch each once to record the final state.
        for mid in sorted(self._watched - live_ids):
            try:
                snap = provider.match_snapshot(mid)
            except Exception as exc:
                self.last_error = str(exc)
                continue
            reports.append(self.pipeline.ingest(snap))
            if snap.match.status.is_active:
                live_ids.add(mid)
        if not live.stale:
            self._watched = live_ids
        # Kick-offs: scheduled matches starting soon become live on a later tick;
        # seed them now so their "match start" alert is not treated as first sight.
        now = self.clock()
        for match in self._upcoming(now):
            stored, _ = self.pipeline.store.get_match_state(match.id)
            if stored is None:
                self.pipeline.store.save_match_state(match, [])
        self.last_tick = now
        return reports

    def _upcoming(self, now: datetime) -> list[Match]:
        day = now.date().isoformat()
        try:
            fresh = self.gateway.get(f"fixtures:{day}", 60, lambda: self.gateway.provider.fixtures(
                datetime.fromisoformat(day + "T00:00:00+00:00"),
                datetime.fromisoformat(day + "T00:00:00+00:00") + timedelta(days=1)))
        except Exception:
            return []
        soon = now + timedelta(minutes=30)
        return [m for m in fresh.value if m.status == MatchStatus.SCHEDULED and m.start_time_utc <= soon]

    # ---- background thread ----------------------------------------------

    def start(self) -> None:
        if self._thread is not None:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="live-refresher", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

    def _run(self) -> None:
        while not self._stop.is_set():
            try:
                self.tick()
            except Exception:  # keep polling; one bad payload must not kill alerts
                log.exception("live refresh tick failed")
            self._stop.wait(self.interval)
