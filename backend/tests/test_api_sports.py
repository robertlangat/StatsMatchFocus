"""API-Sports adapter against sample payloads shaped like its documentation.

These do not prove live compatibility (see docs/VERIFICATION.md); they lock in
the mapping rules: statuses, UTC times, null-as-unavailable, VAR handling.
"""

from datetime import datetime
from pathlib import Path

import pytest

from app.domain.models import EventType, MatchStatus, Side
from app.domain.timeutil import UTC
from app.providers.api_sports import ApiSportsProvider, map_status, resolve_season
from app.providers.base import NotSupported, ProviderError, RateLimited

COVERAGE = Path(__file__).resolve().parents[1] / "config" / "coverage.json"
NOW = datetime(2026, 12, 6, 15, 0, tzinfo=UTC)

FIXTURE = {
    "fixture": {"id": 1208000, "date": "2026-12-06T15:00:00+00:00", "timestamp": 1796569200,
                "venue": {"name": "Sample Ground"},
                "status": {"long": "Second Half", "short": "2H", "elapsed": 67, "extra": None}},
    "league": {"id": 39, "name": "Premier League", "round": "Regular Season - 15"},
    "teams": {"home": {"id": 40, "name": "Home FC"}, "away": {"id": 50, "name": "Away FC"}},
    "goals": {"home": 1, "away": 1},
    "score": {"halftime": {"home": 1, "away": 0}, "fulltime": {"home": None, "away": None},
              "extratime": {"home": None, "away": None}, "penalty": {"home": None, "away": None}},
    "events": [
        {"time": {"elapsed": 12, "extra": None}, "team": {"id": 40}, "player": {"id": 1, "name": "A. Striker"},
         "assist": {"id": 2, "name": "B. Winger"}, "type": "Goal", "detail": "Normal Goal"},
        {"time": {"elapsed": 30, "extra": None}, "team": {"id": 50}, "player": {"id": 3, "name": "C. Back"},
         "assist": {"id": None, "name": None}, "type": "Card", "detail": "Yellow Card"},
        {"time": {"elapsed": 55, "extra": None}, "team": {"id": 50}, "player": {"id": 4, "name": "D. Nine"},
         "assist": {}, "type": "Goal", "detail": "Normal Goal"},
        {"time": {"elapsed": 60, "extra": None}, "team": {"id": 40}, "player": {"id": 5, "name": "E. Ten"},
         "assist": {}, "type": "Goal", "detail": "Normal Goal"},
        {"time": {"elapsed": 62, "extra": None}, "team": {"id": 40}, "player": {"id": 5, "name": "E. Ten"},
         "assist": {}, "type": "Var", "detail": "Goal cancelled"},
        {"time": {"elapsed": 45, "extra": 2}, "team": {"id": 40}, "player": {"id": 6, "name": "F. Sub"},
         "assist": {"id": 7, "name": "G. Starter"}, "type": "subst", "detail": "Substitution 1"},
    ],
    "lineups": [
        {"team": {"id": 40}, "formation": "4-3-3", "coach": {"name": "Coach H"},
         "startXI": [{"player": {"id": 1, "name": "A. Striker", "number": 9, "pos": "F"}}],
         "substitutes": [{"player": {"id": 6, "name": "F. Sub", "number": 14, "pos": "M"}}]},
        {"team": {"id": 50}, "formation": "5-4-1", "coach": {"name": "Coach A"}, "startXI": [], "substitutes": []},
    ],
    "statistics": [
        {"team": {"id": 40}, "statistics": [{"type": "Ball Possession", "value": "61%"},
                                            {"type": "Total Shots", "value": 11},
                                            {"type": "Red Cards", "value": None},
                                            {"type": "expected_goals", "value": "1.42"}]},
        {"team": {"id": 50}, "statistics": [{"type": "Ball Possession", "value": "39%"},
                                            {"type": "Total Shots", "value": 4},
                                            {"type": "Red Cards", "value": None},
                                            {"type": "expected_goals", "value": "0.38"}]},
    ],
}


def fake_http(routes, headers=None):
    calls = []

    def get(url, params, hdrs):
        calls.append((url, dict(params)))
        assert hdrs["x-apisports-key"] == "test-key"
        for suffix, body in routes.items():
            if url.endswith(suffix):
                return (200, headers or {"x-ratelimit-requests-remaining": "90"},
                        {"errors": [], "response": body} if not isinstance(body, dict) else body)
        return 200, {}, {"errors": [], "response": []}

    get.calls = calls
    return get


def provider(routes, **kw):
    return ApiSportsProvider("test-key", COVERAGE, http_get=fake_http(routes, **kw), clock=lambda: NOW)


def test_status_codes_map_to_app_statuses():
    assert map_status("NS") == MatchStatus.SCHEDULED
    assert map_status("2H") == MatchStatus.LIVE
    assert map_status("HT") == MatchStatus.BREAK
    assert map_status("P2") == MatchStatus.LIVE
    assert map_status("PEN") == MatchStatus.FINISHED
    assert map_status("PST") == MatchStatus.POSTPONED
    assert map_status("CANC") == MatchStatus.CANCELLED
    assert map_status("INTR") == MatchStatus.SUSPENDED


def test_season_rules():
    assert resolve_season("auto-eu", datetime(2026, 12, 6, tzinfo=UTC)) == 2026
    assert resolve_season("auto-eu", datetime(2027, 3, 1, tzinfo=UTC)) == 2026
    assert resolve_season("auto-nfl", datetime(2027, 1, 20, tzinfo=UTC)) == 2026
    assert resolve_season("auto-split", datetime(2026, 12, 6, tzinfo=UTC)) == "2026-2027"


def test_football_fixture_parsing_and_var_cancellation():
    p = provider({"/fixtures": [FIXTURE]})
    snap = p.match_snapshot("as-fb-1208000")
    m = snap.match
    assert m.status == MatchStatus.LIVE and m.clock == "67'"
    assert m.start_time_utc == datetime.fromtimestamp(1796569200, UTC)
    assert m.home_name == "Home FC" and m.competition_id == "as-fb-39"
    assert [p.label for p in m.period_scores] == ["1st half"]
    goals = [e for e in snap.events if e.type == EventType.GOAL]
    assert len(goals) == 3
    cancelled = [e for e in goals if e.retracted]
    assert len(cancelled) == 1 and cancelled[0].player_name == "E. Ten"
    assert cancelled[0].retraction_reason == "VAR: Goal cancelled"
    sub = next(e for e in snap.events if e.type == EventType.SUBSTITUTION)
    assert sub.clock == "45+2'" and sub.side == Side.HOME
    assert len({e.id for e in snap.events}) == len(snap.events)


def test_football_detail_stats_keep_null_as_unavailable():
    detail = provider({"/fixtures": [FIXTURE]}).match_detail("as-fb-1208000")
    stats = {s.key: s for s in detail.statistics}
    assert stats["possession"].home == 61 and stats["possession"].unit == "%"
    assert stats["red_cards"].home is None  # never coerced to 0
    assert stats["expected_goals"].away == 0.38
    assert detail.lineups[0].formation == "4-3-3" and detail.lineups[1].formation == "5-4-1"


def test_errors_reported_in_200_body_raise():
    p = provider({"/fixtures": {"errors": {"requests": "You have reached the request limit for the day"},
                                "response": []}})
    with pytest.raises(RateLimited):
        p.match_snapshot("as-fb-1")
    p = provider({"/fixtures": {"errors": {"token": "Error/Missing application key"}, "response": []}})
    with pytest.raises(ProviderError):
        p.match_snapshot("as-fb-1")


def test_quota_header_is_reported():
    seen = []
    p = ApiSportsProvider("test-key", COVERAGE, http_get=fake_http({"/fixtures": [FIXTURE]}),
                          clock=lambda: NOW, on_quota=seen.append)
    p.match_snapshot("as-fb-1208000")
    assert seen == [90]


def test_fixtures_are_filtered_to_configured_competitions():
    other = {**FIXTURE, "league": {"id": 999, "name": "Not configured"}}
    p = provider({"/fixtures": [FIXTURE, other], "/games": []})
    ms = p.fixtures(datetime(2026, 12, 6, tzinfo=UTC), datetime(2026, 12, 7, tzinfo=UTC))
    assert [m.competition_id for m in ms] == ["as-fb-39"]


def test_live_poll_uses_one_call_for_all_football():
    http = fake_http({"/fixtures": [FIXTURE], "/games": []})
    p = ApiSportsProvider("test-key", COVERAGE, http_get=http, clock=lambda: NOW)
    snaps = p.live_snapshots()
    football_calls = [c for c in http.calls if "football.api-sports" in c[0] and "v3" in c[0]]
    assert len(football_calls) == 1 and "live" in football_calls[0][1]
    assert snaps[0].complete


def test_other_sports_parse():
    nfl = {"game": {"id": 77, "week": "Week 14", "date": {"timestamp": 1796590800},
                    "status": {"short": "Q3", "long": "Third Quarter", "timer": "08:41"}, "venue": {"name": "V"}},
           "league": {"id": 1, "name": "NFL"},
           "teams": {"home": {"id": 10, "name": "Home"}, "away": {"id": 11, "name": "Away"}},
           "scores": {"home": {"quarter_1": 7, "quarter_2": 10, "quarter_3": None, "total": 17},
                      "away": {"quarter_1": 7, "quarter_2": 7, "quarter_3": None, "total": 14}}}
    events = [{"quarter": "3rd Quarter", "minute": "05:12", "team": {"id": 10}, "player": {"name": "RB One"},
               "type": "TD", "comment": "12 yd run"}]
    p = provider({"american-football.api-sports.io/games": [nfl],
                  "american-football.api-sports.io/games/events": events})
    snap = p.match_snapshot("as-af-77")
    assert snap.match.status == MatchStatus.LIVE and snap.match.score.home == 17
    assert [x.label for x in snap.match.period_scores] == ["Q1", "Q2"]
    assert snap.events[0].type == EventType.TOUCHDOWN and snap.events[0].points == 6

    hockey = {"id": 5, "timestamp": 1796590800, "timer": "12", "status": {"short": "P2", "long": "Second Period"},
              "league": {"id": 57, "name": "NHL"},
              "teams": {"home": {"id": 1, "name": "H"}, "away": {"id": 2, "name": "A"}},
              "scores": {"home": 2, "away": 1}, "periods": {"first": "1-1", "second": "1-0", "third": None}}
    hp = provider({"hockey.api-sports.io/games": [hockey], "hockey.api-sports.io/games/events": []})
    hm = hp.match_snapshot("as-ih-5").match
    assert [x.label for x in hm.period_scores] == ["P1", "P2"] and hm.status == MatchStatus.LIVE


def test_tennis_and_cricket_report_unavailable_and_no_webhooks():
    p = provider({})
    caps = {c.sport.value: c for c in p.capabilities()}
    assert caps["tennis"].competitions == () and not caps["tennis"].supports("fixtures")
    assert caps["cricket"].competitions == ()
    assert caps["football"].supports("lineups") and not caps["football"].supports("commentary")
    assert p.commentary("as-fb-1") is None
    with pytest.raises(NotSupported):
        p.parse_webhook({}, b"{}")
