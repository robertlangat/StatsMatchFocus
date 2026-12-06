"""Reconcile provider snapshots into a single, consistent match state.

Providers resend whole event lists on every poll, retry webhooks, deliver
updates out of order, nudge an event's clock from 45' to 45+1', and silently
drop a goal after a VAR review. ``reconcile`` turns each incoming snapshot into
an explicit diff (added / updated / retracted / reinstated) against what we
already hold, so the rest of the system (notifications, commentary, caches)
never has to guess.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import datetime

from .models import SCORING_EVENTS, EventType, Match, MatchEvent, MatchStatus

# Two unmatched events of the same type/side/player whose positions differ by
# at most this many sort units (seconds of play) are the same event whose
# clock the provider corrected.
CLOCK_TOLERANCE = 180


@dataclass(frozen=True)
class Snapshot:
    match: Match
    events: list[MatchEvent]
    # True when ``events`` is the provider's complete list for the match, so an
    # event that disappears was removed by the provider. Partial pushes (one
    # event per webhook) set this to False.
    complete: bool = True


@dataclass(frozen=True)
class EventChange:
    kind: str  # added | updated | retracted | reinstated
    event: MatchEvent
    previous: MatchEvent | None = None


@dataclass
class ReconcileResult:
    match: Match
    events: list[MatchEvent]
    changes: list[EventChange] = field(default_factory=list)
    previous_status: MatchStatus | None = None
    score_changed: bool = False
    score_corrected: bool = False
    rescheduled: bool = False
    duplicates_ignored: int = 0
    ignored_as_stale: bool = False

    def of_kind(self, kind: str) -> list[EventChange]:
        return [c for c in self.changes if c.kind == kind]

    @property
    def status_changed(self) -> bool:
        return self.previous_status is not None and self.previous_status != self.match.status

    @property
    def has_changes(self) -> bool:
        return bool(
            self.changes
            or self.status_changed
            or self.score_changed
            or self.rescheduled
        )


def fingerprint(event: MatchEvent) -> str:
    """Stable identity for providers that do not send event ids."""
    who = (event.player_id or event.player_name or "").strip().lower()
    return "|".join(
        [
            event.match_id,
            event.type.value,
            event.side.value if event.side else "-",
            event.period or "-",
            event.clock or "-",
            who,
        ]
    )


def _content(event: MatchEvent) -> tuple:
    """Fields whose change counts as a meaningful update (revision is excluded)."""
    return (
        event.type,
        event.side,
        event.period,
        event.clock,
        event.sort_key,
        event.player_id,
        event.player_name,
        event.assist_player_name,
        event.detail,
        event.points,
        event.retracted,
    )


def _same_actor(a: MatchEvent, b: MatchEvent) -> bool:
    if a.type != b.type or a.side != b.side:
        return False
    if a.player_id and b.player_id:
        return a.player_id == b.player_id
    if a.player_name and b.player_name:
        return a.player_name.strip().lower() == b.player_name.strip().lower()
    return True


def _dedupe_incoming(events: list[MatchEvent]) -> tuple[list[MatchEvent], int]:
    """Drop repeated copies inside one payload, keeping the last (newest) copy."""
    by_id: dict[str, MatchEvent] = {}
    order: list[str] = []
    duplicates = 0
    for event in events:
        if event.id in by_id:
            duplicates += 1
        else:
            order.append(event.id)
        by_id[event.id] = event
    return [by_id[i] for i in order], duplicates


def _is_older(incoming: Match, current: Match) -> bool:
    if incoming.provider_updated_at is None or current.provider_updated_at is None:
        return False
    return incoming.provider_updated_at < current.provider_updated_at


def reconcile(
    previous_match: Match | None,
    previous_events: list[MatchEvent],
    snapshot: Snapshot,
) -> ReconcileResult:
    incoming_match = snapshot.match

    # A retried webhook or a slow poll can deliver an older snapshot after a
    # newer one. Applying it would briefly "un-score" a goal, so ignore it.
    if previous_match is not None and _is_older(incoming_match, previous_match):
        return ReconcileResult(
            match=previous_match,
            events=list(previous_events),
            ignored_as_stale=True,
        )

    incoming, duplicates = _dedupe_incoming(snapshot.events)
    current: dict[str, MatchEvent] = {e.id: e for e in previous_events}
    matched_previous: set[str] = set()
    changes: list[EventChange] = []
    merged: dict[str, MatchEvent] = dict(current)

    unmatched_incoming: list[MatchEvent] = []
    for event in incoming:
        old = current.get(event.id)
        if old is None:
            unmatched_incoming.append(event)
            continue
        matched_previous.add(old.id)
        counter = [0]
        _apply(old, event, merged, changes, counter)
        duplicates += counter[0]

    # Second pass: a provider without stable ids changed an event's clock,
    # which changed its fingerprint. Pair it with the closest old event.
    for event in unmatched_incoming:
        candidate = None
        best = None
        for old in current.values():
            if old.id in matched_previous or old.retracted:
                continue
            if not _same_actor(old, event):
                continue
            distance = abs(old.sort_key - event.sort_key)
            if distance <= CLOCK_TOLERANCE and (best is None or distance < best):
                candidate, best = old, distance
        if candidate is not None:
            matched_previous.add(candidate.id)
            # Keep the original id so clients and notification keys stay stable.
            moved = replace(event, id=candidate.id)
            counter = [0]
            _apply(candidate, moved, merged, changes, counter)
            duplicates += counter[0]
        else:
            # An event first seen already retracted is recorded for the
            # timeline; notifications ignore added events that are retracted.
            merged[event.id] = event
            changes.append(EventChange("added", event))

    if snapshot.complete:
        var_notes = [
            e for e in incoming
            if e.type == EventType.VAR_DECISION and e.id not in current and e.detail
        ]
        for old in current.values():
            if old.id in matched_previous or old.retracted:
                continue
            # Feeds often drop the goal and add a VAR entry in the same update:
            # quote that decision as the reason when it is close in time.
            note = next((v.detail for v in var_notes if v.side in (old.side, None)
                         and 0 <= v.sort_key - old.sort_key <= 600), None)
            retracted = replace(
                old,
                retracted=True,
                retraction_reason=old.retraction_reason or note or "Removed by the data provider",
                revision=old.revision + 1,
            )
            merged[old.id] = retracted
            changes.append(EventChange("retracted", retracted, old))

    events = sorted(merged.values(), key=lambda e: (e.sort_key, e.id))

    result = ReconcileResult(
        match=incoming_match,
        events=events,
        changes=changes,
        duplicates_ignored=duplicates,
    )
    if previous_match is not None:
        result.previous_status = previous_match.status
        old_score, new_score = previous_match.score, incoming_match.score
        result.score_changed = old_score != new_score
        result.score_corrected = _decreased(old_score.home, new_score.home) or _decreased(
            old_score.away, new_score.away
        )
        result.rescheduled = previous_match.start_time_utc != incoming_match.start_time_utc
        if result.rescheduled and incoming_match.original_start_time_utc is None:
            # Remember the first published kickoff so the app can say "moved from".
            original = previous_match.original_start_time_utc or previous_match.start_time_utc
            result.match = replace(incoming_match, original_start_time_utc=original)
    if any(
        c.kind == "retracted" and c.event.type in SCORING_EVENTS for c in changes
    ):
        result.score_corrected = True
    return result


def _apply(
    old: MatchEvent,
    new: MatchEvent,
    merged: dict[str, MatchEvent],
    changes: list[EventChange],
    duplicate_counter: list[int],
) -> None:
    if _content(old) == _content(new):
        duplicate_counter[0] += 1  # identical resend, e.g. every poll
        return
    if not old.retracted and new.retracted:
        kind = "retracted"
    elif old.retracted and not new.retracted:
        kind = "reinstated"
    else:
        kind = "updated"
    updated = replace(new, revision=max(old.revision, new.revision) + 1)
    merged[old.id] = updated
    changes.append(EventChange(kind, updated, old))


def _decreased(old: int | None, new: int | None) -> bool:
    return old is not None and new is not None and new < old


def is_stale(last_success: datetime | None, now: datetime, max_age_seconds: int) -> bool:
    if last_success is None:
        return True
    return (now - last_success).total_seconds() > max_age_seconds
