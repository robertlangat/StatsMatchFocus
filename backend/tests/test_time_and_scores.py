"""Local time conversion and the Scores read model."""

from datetime import date, datetime, timedelta

import pytest

from app.domain.models import MatchStatus, Sport
from app.domain.timeutil import UTC, InvalidTimezone, ensure_utc, local_date_of, local_day_window, parse_iso


def test_local_day_window_for_nairobi_is_shifted_three_hours():
    start, end = local_day_window(date(2026, 12, 6), "Africa/Nairobi")
    assert start == datetime(2026, 12, 5, 21, 0, tzinfo=UTC)
    assert end == datetime(2026, 12, 6, 21, 0, tzinfo=UTC)


def test_dst_day_is_23_hours_long():
    start, end = local_day_window(date(2026, 3, 8), "America/New_York")
    assert (end - start) == timedelta(hours=23)


def test_late_kickoff_lands_on_the_next_local_day_east_of_utc():
    kickoff = datetime(2026, 12, 6, 22, 30, tzinfo=UTC)
    assert local_date_of(kickoff, "Africa/Nairobi") == date(2026, 12, 7)
    assert local_date_of(kickoff, "Pacific/Honolulu") == date(2026, 12, 6)


def test_naive_datetimes_are_rejected_and_offsets_normalised():
    with pytest.raises(ValueError):
        ensure_utc(datetime(2026, 12, 6, 12, 0))
    assert parse_iso("2026-12-06T15:00:00+03:00") == datetime(2026, 12, 6, 12, 0, tzinfo=UTC)
    assert parse_iso("2026-12-06T12:00:00Z").tzinfo == UTC


def test_unknown_timezone_is_a_clear_error():
    with pytest.raises(InvalidTimezone):
        local_day_window(date(2026, 12, 6), "Mars/Olympus")


def test_today_has_all_six_sports_and_every_status(container):
    body = container.queries.scores(date(2026, 12, 6), "UTC")
    matches = [m for g in body["groups"] for m in g["matches"]]
    assert {m["sport"] for m in matches} == {s.value for s in Sport}
    statuses = {m["status"] for m in matches}
    assert {"live", "break", "scheduled", "postponed"} <= statuses
    assert body["demo"] is True and all(m["is_demo"] for m in matches)
    assert all(m["start_time"].endswith("Z") for m in matches)
    assert body["freshness"]["stale"] is False and body["freshness"]["last_updated"]


def test_yesterday_results_and_upcoming_fixtures(container):
    y = container.queries.scores(date(2026, 12, 5), "UTC")
    assert {m["status"] for g in y["groups"] for m in g["matches"]} == {"finished"}
    t = container.queries.scores(date(2026, 12, 7), "UTC")
    statuses = {m["status"] for g in t["groups"] for m in g["matches"]}
    assert "cancelled" in statuses


def test_live_filter_and_grouping_by_competition(container):
    body = container.queries.scores(date(2026, 12, 6), "UTC", live_only=True)
    for group in body["groups"]:
        assert all(m["competition_id"] == group["competition"]["id"] for m in group["matches"])
        assert all(m["status"] in ("live", "break") for m in group["matches"])
    assert body["live_count"] == 7


def test_followed_competition_is_listed_first(container):
    body = container.queries.scores(date(2026, 12, 6), "UTC", follow_competitions={"demo-ck-series"})
    assert body["groups"][0]["competition"]["id"] == "demo-ck-series"
    assert body["groups"][0]["followed"] is True
    body = container.queries.scores(date(2026, 12, 6), "UTC", follow_teams={"demo-ih-smr"})
    assert body["groups"][0]["competition"]["id"] == "demo-ih-league"


def test_local_day_selection_moves_matches_between_days(container):
    # The rescheduled cup tie kicks off at 19:45 UTC on 8 Dec = 8 Dec in Nairobi (22:45)
    # but a fixture at 00:30 UTC on 7 Dec belongs to 6 Dec in New York.
    ny = container.queries.scores(date(2026, 12, 6), "America/New_York")
    ids = {m["id"] for g in ny["groups"] for m in g["matches"]}
    assert "demo-ih-n1" in ids  # 00:30 UTC 7 Dec -> 19:30 6 Dec in New York
    utc = container.queries.scores(date(2026, 12, 6), "UTC")
    assert "demo-ih-n1" not in {m["id"] for g in utc["groups"] for m in g["matches"]}


def test_postponed_and_rescheduled_details_are_exposed(container):
    body = container.queries.scores(date(2026, 12, 6), "UTC")
    by_id = {m["id"]: m for g in body["groups"] for m in g["matches"]}
    assert "waterlogged" in by_id["demo-fb-pst-1"]["status_detail"]
    future = container.queries.scores(date(2026, 12, 8), "UTC")
    resched = {m["id"]: m for g in future["groups"] for m in g["matches"]}["demo-fb-resched-1"]
    assert resched["original_start_time"] == "2026-12-07T17:00:00Z"
    assert resched["start_time"] == "2026-12-08T19:45:00Z"


def test_missing_statistics_are_null_not_zero(container):
    detail = container.queries.match("demo-fb-live-1")
    xg = next(s for s in detail["statistics"] if s["key"] == "expected_goals")
    assert xg["home"] is None and xg["away"] is None
    possession = next(s for s in detail["statistics"] if s["key"] == "possession")
    assert possession["home"] == 54 and possession["unit"] == "%"
    # Sports without lineups say so with null, not an empty list.
    assert container.queries.match("demo-bb-live-1")["lineups"] is None


def test_match_detail_is_sport_specific(container):
    tennis = container.queries.match("demo-tn-live-1")
    assert [p["label"] for p in tennis["period_scores"]] == ["Set 1", "Set 2"]
    assert tennis["situation"].startswith("Okafor serving")
    cricket = container.queries.match("demo-ck-live-1")
    assert cricket["period_scores"][1]["away_detail"] == "127/4 (16.2 ov)"
    nfl = container.queries.match("demo-af-live-1")
    assert [p["label"] for p in nfl["period_scores"]] == ["Q1", "Q2", "Q3"]
    football = container.queries.match("demo-fb-live-1")
    assert football["lineups"][0]["formation"] == "4-2-3-1"
    assert football["standings"]["live"] is True


def test_competition_team_player_and_search(container):
    comp = container.queries.competition("demo-fb-league")
    assert comp["standings"]["rows"][0]["position"] == 1
    assert comp["leaders"][0]["category"] == "goals"
    assert comp["fixtures"] and comp["results"]
    team = container.queries.team("demo-fb-nbr")
    assert team["upcoming"][0]["status"] in ("live", "scheduled", "break", "postponed")
    assert team["recent"][0]["status"] == "finished"
    assert team["squad"] and team["news"]
    player = container.queries.player(team["squad"][9]["id"])
    assert player["player"]["season_stats"]["expected_goals"] is None
    found = container.queries.search("rovers")
    assert found["teams"][0]["id"] == "demo-fb-nbr"
    assert container.queries.search("x")["teams"] == []


def test_commentary_licensed_vs_derived(container):
    licensed = container.queries.commentary("demo-fb-live-1")
    assert licensed["mode"] == "licensed"
    assert licensed["source_label"].startswith("Demo commentary")
    derived = container.queries.commentary("demo-ih-y1")
    assert derived["mode"] == "derived"
    assert derived["source_label"] == "Derived from official match events"
    assert derived["entries"][0]["sort_key"] >= derived["entries"][-1]["sort_key"]  # newest first
    # No event feed and no commentary: entries empty, endpoint still answers.
    assert container.queries.commentary("demo-bb-live-1")["entries"] == []


def test_commentary_marks_var_cancellation(container):
    container.refresher.tick()
    for _ in range(5):
        container.provider.advance("demo-fb-live-1")
        container.pipeline.ingest(container.provider.match_snapshot("demo-fb-live-1"))
    entries = container.queries.commentary("demo-fb-live-1")["entries"]
    cancelled = [e for e in entries if e["retracted"]]
    assert cancelled and "Cancelled" in cancelled[0]["text"]


def test_feed_personalisation_and_empty_state(container):
    empty = container.queries.feed(set(), set(), set())
    assert empty["personalized"] is False and empty["suggestions"]["competitions"]
    mine = container.queries.feed({"demo-tn-amw"}, set(), set())
    assert mine["items"][0]["title"].startswith("Mwangi")
    assert mine["items"][0]["source_name"] and mine["items"][0]["url"].startswith("https://")
    assert mine["items"][0]["published_at"].endswith("Z")


def test_device_registration_validation(container):
    from app.services.queries import BadRequest

    ok = container.queries.put_device("abc", {"fcm_token": "t", "alerts_enabled": True,
                                              "follows": [{"kind": "team", "id": "demo-fb-nbr",
                                                           "alerts": ["goal", "nonsense"]}]})
    assert ok["follows"] == 1
    assert container.store.get_device("abc").follows[0].alerts == ("goal",)
    with pytest.raises(BadRequest):
        container.queries.put_device("abc", {"follows": [{"kind": "stadium", "id": "x"}]})


def test_match_status_enum_covers_breaks():
    assert MatchStatus.BREAK.is_active and not MatchStatus.POSTPONED.is_active
