"""Duplicate events, corrections, retractions and out-of-order snapshots."""

from dataclasses import replace
from datetime import datetime, timedelta

from app.domain.match_state import Snapshot, fingerprint, reconcile
from app.domain.models import EventType, Match, MatchEvent, MatchStatus, Score, Side, Sport
from app.domain.timeutil import UTC

T0 = datetime(2026, 12, 6, 12, 0, tzinfo=UTC)


def match(score=(0, 0), status=MatchStatus.LIVE, updated=T0, start=T0) -> Match:
    return Match("m1", Sport.FOOTBALL, "c1", "h", "a", start, status, Score(*score),
                 provider_updated_at=updated)


def goal(n, minute, side=Side.HOME, player="Juma Achieng", **kw) -> MatchEvent:
    return MatchEvent(f"m1-e{n}", "m1", EventType.GOAL, side, None, f"{minute}'", minute * 60,
                      player_name=player, **kw)


def test_first_snapshot_adds_everything():
    r = reconcile(None, [], Snapshot(match((1, 0)), [goal(1, 10)]))
    assert [c.kind for c in r.changes] == ["added"]
    assert r.previous_status is None


def test_identical_resend_is_not_a_change():
    first = reconcile(None, [], Snapshot(match((1, 0)), [goal(1, 10)]))
    again = reconcile(first.match, first.events, Snapshot(match((1, 0)), [goal(1, 10)]))
    assert again.changes == []
    assert again.duplicates_ignored == 1
    assert not again.has_changes


def test_duplicate_event_inside_one_payload_is_collapsed():
    r = reconcile(None, [], Snapshot(match((1, 0)), [goal(1, 10), goal(1, 10)]))
    assert len(r.events) == 1
    assert r.duplicates_ignored == 1


def test_clock_correction_without_ids_is_an_update_not_a_new_goal():
    # Providers without event ids: identity is a fingerprint that includes the clock.
    g = goal(0, 45)
    g = replace(g, id=fingerprint(g))
    first = reconcile(None, [], Snapshot(match((1, 0)), [g]))
    moved = replace(g, clock="45+1'", sort_key=46 * 60)
    moved = replace(moved, id=fingerprint(moved))
    r = reconcile(first.match, first.events, Snapshot(match((1, 0), updated=T0 + timedelta(seconds=5)), [moved]))
    assert [c.kind for c in r.changes] == ["updated"]
    assert r.events[0].id == g.id  # original id kept so alerts stay deduplicated
    assert r.events[0].clock == "45+1'"


def test_goal_removed_by_provider_is_retracted_and_score_correction_flagged():
    first = reconcile(None, [], Snapshot(match((2, 0)), [goal(1, 10), goal(2, 58)]))
    r = reconcile(first.match, first.events,
                  Snapshot(match((1, 0), updated=T0 + timedelta(seconds=10)), [goal(1, 10)]))
    kinds = {c.kind: c for c in r.changes}
    assert "retracted" in kinds
    assert kinds["retracted"].event.id == "m1-e2"
    assert r.score_corrected
    # The overturned goal stays in the timeline, flagged, for the app to strike through.
    retracted = [e for e in r.events if e.retracted]
    assert len(retracted) == 1 and retracted[0].retraction_reason


def test_explicit_retraction_and_reinstatement():
    first = reconcile(None, [], Snapshot(match((1, 0)), [goal(1, 10)]))
    off = reconcile(first.match, first.events, Snapshot(
        match((0, 0), updated=T0 + timedelta(seconds=1)),
        [goal(1, 10, retracted=True, retraction_reason="VAR: offside")]))
    assert [c.kind for c in off.changes] == ["retracted"]
    assert off.score_corrected
    back = reconcile(off.match, off.events, Snapshot(match((1, 0), updated=T0 + timedelta(seconds=2)),
                                                     [goal(1, 10)]))
    assert [c.kind for c in back.changes] == ["reinstated"]
    assert back.events[0].revision > off.events[0].revision


def test_partial_snapshot_does_not_retract_missing_events():
    first = reconcile(None, [], Snapshot(match((1, 0)), [goal(1, 10)]))
    r = reconcile(first.match, first.events, Snapshot(match((1, 0)), [], complete=False))
    assert r.changes == []


def test_older_snapshot_delivered_late_is_ignored():
    newer = reconcile(None, [], Snapshot(match((2, 0), updated=T0 + timedelta(seconds=30)),
                                         [goal(1, 10), goal(2, 20)]))
    late = reconcile(newer.match, newer.events, Snapshot(match((1, 0), updated=T0), [goal(1, 10)]))
    assert late.ignored_as_stale
    assert late.match.score == Score(2, 0)
    assert not any(e.retracted for e in late.events)


def test_postponed_match_rescheduled_keeps_original_kickoff():
    first = reconcile(None, [], Snapshot(match(status=MatchStatus.POSTPONED, score=(None, None)), []))
    new_start = T0 + timedelta(days=3)
    r = reconcile(first.match, first.events, Snapshot(
        match(status=MatchStatus.SCHEDULED, score=(None, None), start=new_start,
              updated=T0 + timedelta(minutes=1)), []))
    assert r.rescheduled and r.status_changed
    assert r.match.start_time_utc == new_start
    assert r.match.original_start_time_utc == T0
    assert r.match.is_rescheduled
