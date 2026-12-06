"""Deterministic demo provider.

Given the same clock, it always returns the same fixtures, scores, events and
tables. Fixtures are laid out relative to the clock's UTC date: results
yesterday, live and upcoming games today, fixtures over the next few days,
plus a postponed, a cancelled and a rescheduled match.

Two live matches have scripts that ``advance`` steps through, so a developer
(or a test) can watch a goal, a duplicate delivery, a VAR-overturned goal, a
red card, a touchdown overturned on review and a final whistle flow through the
real ingest, notification and commentary pipeline.
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Callable, Mapping

from ..domain.match_state import Snapshot
from ..domain.models import (
    CommentaryEntry,
    Competition,
    EventType,
    Highlight,
    LeaderEntry,
    Leaders,
    Lineup,
    LineupPlayer,
    Match,
    MatchDetail,
    MatchEvent,
    MatchStatus,
    NewsItem,
    PeriodScore,
    Player,
    Score,
    Side,
    Sport,
    StandingRow,
    Standings,
    StatLine,
    Team,
)
from ..domain.timeutil import UTC, utc_now
from . import demo_data as data
from .base import NotSupported, PlayerPerformance, ProviderError, SearchResults, SportCapabilities

Clock = Callable[[], datetime]

H, A = Side.HOME, Side.AWAY


@dataclass
class MatchRecord:
    match: Match
    events: list[MatchEvent] = field(default_factory=list)
    stats: list[StatLine] | None = None
    lineups: list[Lineup] | None = None
    commentary: list[CommentaryEntry] | None = None
    highlights: list[Highlight] = field(default_factory=list)
    resend_duplicate_of: str | None = None


# --------------------------------------------------------------------------- helpers


def player_name(team_id: str, idx: int) -> str:
    h = sum(ord(c) for c in team_id)
    return f"{data.FIRST_NAMES[(h + idx * 7) % len(data.FIRST_NAMES)]} " \
           f"{data.LAST_NAMES[(h * 3 + idx * 5) % len(data.LAST_NAMES)]}"


def _day(anchor: datetime, offset: int, hour: int, minute: int = 0) -> datetime:
    d = anchor.date() + timedelta(days=offset)
    return datetime(d.year, d.month, d.day, hour, minute, tzinfo=UTC)


def _minutes_ago(anchor: datetime, minutes: int) -> datetime:
    return (anchor - timedelta(minutes=minutes)).replace(second=0, microsecond=0)


def _hours_ahead(anchor: datetime, hours: int) -> datetime:
    t = anchor + timedelta(hours=hours)
    return t.replace(minute=(t.minute // 15) * 15, second=0, microsecond=0)


def _ev(mid: str, n: int, etype: EventType, side: Side | None, clock: str | None, sort: int,
        player: str | None = None, assist: str | None = None, detail: str | None = None,
        points: int | None = None, period: str | None = None) -> MatchEvent:
    return MatchEvent(
        id=f"{mid}-e{n}", match_id=mid, type=etype, side=side, period=period, clock=clock,
        sort_key=sort, player_name=player, assist_player_name=assist, detail=detail, points=points,
    )


def _match(mid: str, sport: Sport, comp: str, home: str, away: str, start: datetime,
           status: MatchStatus, score: tuple[int | None, int | None] = (None, None),
           **kwargs) -> Match:
    ht, at = data.TEAMS_BY_ID[home], data.TEAMS_BY_ID[away]
    return Match(
        id=mid, sport=sport, competition_id=comp, home_team_id=home, away_team_id=away,
        start_time_utc=start, status=status, score=Score(*score),
        venue=data.VENUES.get(home), is_demo=True,
        home_name=ht.name, away_name=at.name, home_short=ht.short_name, away_short=at.short_name,
        competition_name=data.COMPETITIONS_BY_ID[comp].name, **kwargs,
    )


def _football_stats(poss: int, shots: tuple[int, int], on_target: tuple[int, int],
                    corners: tuple[int, int], fouls: tuple[int, int],
                    yellows: tuple[int, int]) -> list[StatLine]:
    return [
        StatLine("possession", "Possession", poss, 100 - poss, "%"),
        StatLine("shots", "Shots", *shots),
        StatLine("shots_on_target", "Shots on target", *on_target),
        StatLine("corners", "Corners", *corners),
        StatLine("fouls", "Fouls", *fouls),
        StatLine("yellow_cards", "Yellow cards", *yellows),
        # Deliberately missing so the app's "Unavailable" path is exercised.
        StatLine("expected_goals", "Expected goals (xG)", None, None),
    ]


def _lineup(team_id: str, side: Side, formation: str, coach: str) -> Lineup:
    positions = data.POSITIONS[Sport.FOOTBALL]
    starters = tuple(
        LineupPlayer(f"{team_id}-p{i}", player_name(team_id, i), i + 1, positions[i], captain=(i == 5))
        for i in range(11)
    )
    bench = tuple(
        LineupPlayer(f"{team_id}-p{i}", player_name(team_id, i), i + 1, positions[i])
        for i in range(11, 15)
    )
    return Lineup(side, formation, starters, bench, coach, confirmed=True)


# --------------------------------------------------------------------------- fixtures


def build_records(anchor: datetime) -> dict[str, MatchRecord]:
    records: dict[str, MatchRecord] = {}

    def add(rec: MatchRecord) -> None:
        rec.match.provider_updated_at = anchor
        records[rec.match.id] = rec

    fb, cup = "demo-fb-league", "demo-fb-cup"
    p = player_name

    # ---- Football --------------------------------------------------------
    mid = "demo-fb-y1"
    add(MatchRecord(
        _match(mid, Sport.FOOTBALL, fb, "demo-fb-nbr", "demo-fb-ega", _day(anchor, -1, 19, 0),
               MatchStatus.FINISHED, (2, 1), clock="FT", period_label="Full time",
               period_scores=[PeriodScore("1st half", 1, 0), PeriodScore("2nd half", 1, 1)],
               has_lineups=True, has_statistics=True, round="Matchday 15"),
        events=[
            _ev(mid, 1, EventType.MATCH_START, None, "0'", 0, period="1st half"),
            _ev(mid, 2, EventType.GOAL, H, "17'", 17 * 60, p("demo-fb-nbr", 9), p("demo-fb-nbr", 7)),
            _ev(mid, 3, EventType.YELLOW_CARD, A, "38'", 38 * 60, p("demo-fb-ega", 3)),
            _ev(mid, 4, EventType.GOAL, A, "61'", 61 * 60, p("demo-fb-ega", 8), detail="Header"),
            _ev(mid, 5, EventType.SUBSTITUTION, H, "70'", 70 * 60, p("demo-fb-nbr", 13),
                detail=f"Replaces {p('demo-fb-nbr', 8)}"),
            _ev(mid, 6, EventType.PENALTY_GOAL, H, "88'", 88 * 60, p("demo-fb-nbr", 13)),
            _ev(mid, 7, EventType.MATCH_END, None, "90+5'", 95 * 60),
        ],
        stats=_football_stats(58, (14, 9), (6, 3), (7, 2), (10, 13), (1, 3)),
        lineups=[_lineup("demo-fb-nbr", H, "4-3-3", "Coach Ada Mbeki"),
                 _lineup("demo-fb-ega", A, "4-4-2", "Coach Lars Wenning")],
        highlights=[Highlight("demo-hl-1", mid, "Extended highlights (demo placeholder link)",
                              "https://example.com/statsmatchfocus-demo/highlights/demo-fb-y1",
                              "Demo placeholder – not a real video")],
    ))
    mid = "demo-fb-y2"
    add(MatchRecord(
        _match(mid, Sport.FOOTBALL, fb, "demo-fb-rvt", "demo-fb-kiu", _day(anchor, -1, 16, 30),
               MatchStatus.FINISHED, (0, 0), clock="FT", period_label="Full time",
               period_scores=[PeriodScore("1st half", 0, 0), PeriodScore("2nd half", 0, 0)],
               has_statistics=True, round="Matchday 15"),
        events=[_ev(mid, 1, EventType.MATCH_START, None, "0'", 0),
                _ev(mid, 2, EventType.MATCH_END, None, "90+3'", 93 * 60)],
        stats=_football_stats(47, (8, 10), (2, 4), (3, 6), (12, 9), (2, 2)),
    ))

    # The scripted live match.
    mid = "demo-fb-live-1"
    add(MatchRecord(
        _match(mid, Sport.FOOTBALL, fb, "demo-fb-pwc", "demo-fb-nbr", _minutes_ago(anchor, 36),
               MatchStatus.LIVE, (1, 0), clock="34'", period_label="1st half",
               has_commentary=True, has_lineups=True, has_statistics=True, round="Matchday 16"),
        events=[
            _ev(mid, 1, EventType.MATCH_START, None, "0'", 0, period="1st half"),
            _ev(mid, 2, EventType.YELLOW_CARD, H, "22'", 22 * 60, p("demo-fb-pwc", 3)),
            _ev(mid, 3, EventType.GOAL, H, "29'", 29 * 60, p("demo-fb-pwc", 8), p("demo-fb-pwc", 6)),
        ],
        stats=_football_stats(54, (6, 3), (2, 1), (3, 1), (5, 6), (1, 0)),
        lineups=[_lineup("demo-fb-pwc", H, "4-2-3-1", "Coach Tomas Riedel"),
                 _lineup("demo-fb-nbr", A, "4-3-3", "Coach Ada Mbeki")],
        commentary=[
            CommentaryEntry(f"{mid}-c1", mid, "0'", 0,
                            "Kick-off at Portwell Park under clear skies.", "Demo commentary (sample text)"),
            CommentaryEntry(f"{mid}-c2", mid, "12'", 12 * 60,
                            "Northbridge settle into long spells of possession.",
                            "Demo commentary (sample text)"),
            CommentaryEntry(f"{mid}-c3", mid, "29'", 29 * 60,
                            f"GOAL! {p('demo-fb-pwc', 8)} finishes low after a sharp one-two.",
                            "Demo commentary (sample text)", event_id=f"{mid}-e3"),
        ],
    ))
    mid = "demo-fb-ht-1"
    add(MatchRecord(
        _match(mid, Sport.FOOTBALL, fb, "demo-fb-ega", "demo-fb-rvt", _minutes_ago(anchor, 52),
               MatchStatus.BREAK, (0, 2), clock="HT", period_label="Half-time",
               period_scores=[PeriodScore("1st half", 0, 2)], has_statistics=True, round="Matchday 16"),
        events=[
            _ev(mid, 1, EventType.MATCH_START, None, "0'", 0),
            _ev(mid, 2, EventType.GOAL, A, "11'", 11 * 60, p("demo-fb-rvt", 9)),
            _ev(mid, 3, EventType.OWN_GOAL, A, "40'", 40 * 60, p("demo-fb-ega", 2)),
            _ev(mid, 4, EventType.PERIOD_END, None, "45+1'", 46 * 60, detail="Half-time"),
        ],
        stats=_football_stats(61, (7, 4), (1, 3), (5, 1), (4, 7), (0, 1)),
    ))
    add(MatchRecord(_match("demo-fb-t1", Sport.FOOTBALL, fb, "demo-fb-kiu", "demo-fb-hmf",
                           _hours_ahead(anchor, 3), MatchStatus.SCHEDULED, round="Matchday 16")))
    add(MatchRecord(_match("demo-fb-pst-1", Sport.FOOTBALL, cup, "demo-fb-hmf", "demo-fb-nbr",
                           _hours_ahead(anchor, 5), MatchStatus.POSTPONED,
                           status_detail="Postponed – waterlogged pitch. New date to be confirmed.",
                           round="Quarter-final")))
    add(MatchRecord(_match("demo-fb-resched-1", Sport.FOOTBALL, cup, "demo-fb-rvt", "demo-fb-ega",
                           _day(anchor, 2, 19, 45), MatchStatus.SCHEDULED,
                           original_start_time_utc=_day(anchor, 1, 17, 0),
                           status_detail="Rescheduled for TV coverage.", round="Quarter-final")))
    add(MatchRecord(_match("demo-fb-canc-1", Sport.FOOTBALL, cup, "demo-fb-pwc", "demo-fb-kiu",
                           _day(anchor, 1, 15, 0), MatchStatus.CANCELLED,
                           status_detail="Cancelled – the competition has withdrawn this fixture.",
                           round="Quarter-final")))
    add(MatchRecord(_match("demo-fb-n1", Sport.FOOTBALL, fb, "demo-fb-nbr", "demo-fb-rvt",
                           _day(anchor, 1, 19, 0), MatchStatus.SCHEDULED, round="Matchday 17")))
    add(MatchRecord(_match("demo-fb-n2", Sport.FOOTBALL, fb, "demo-fb-ega", "demo-fb-kiu",
                           _day(anchor, 3, 14, 0), MatchStatus.SCHEDULED, round="Matchday 17")))
    add(MatchRecord(_match("demo-fb-n3", Sport.FOOTBALL, fb, "demo-fb-hmf", "demo-fb-pwc",
                           _day(anchor, 5, 16, 30), MatchStatus.SCHEDULED, round="Matchday 18")))

    # ---- American football ----------------------------------------------
    af = "demo-af-league"
    mid = "demo-af-y1"
    add(MatchRecord(
        _match(mid, Sport.AMERICAN_FOOTBALL, af, "demo-af-pst", "demo-af-lsh", _day(anchor, -1, 18, 0),
               MatchStatus.FINISHED, (27, 24), clock="Final", period_label="Final",
               period_scores=[PeriodScore("Q1", 7, 3), PeriodScore("Q2", 10, 7),
                              PeriodScore("Q3", 3, 7), PeriodScore("Q4", 7, 7)],
               has_statistics=True, round="Week 12"),
        events=[
            _ev(mid, 1, EventType.TOUCHDOWN, H, "Q1 09:12", 348, p("demo-af-pst", 1), points=6, period="Q1"),
            _ev(mid, 2, EventType.EXTRA_POINT, H, "Q1 09:12", 349, p("demo-af-pst", 5), points=1, period="Q1"),
            _ev(mid, 3, EventType.FIELD_GOAL, A, "Q1 02:40", 740, p("demo-af-lsh", 5), points=3, period="Q1"),
            _ev(mid, 4, EventType.TOUCHDOWN, H, "Q4 00:41", 3559, p("demo-af-pst", 2), points=6, period="Q4",
                detail="Game-winning catch"),
        ],
        stats=[StatLine("total_yards", "Total yards", 388, 351), StatLine("passing_yards", "Passing yards", 251, 270),
               StatLine("rushing_yards", "Rushing yards", 137, 81), StatLine("turnovers", "Turnovers", 1, 2),
               StatLine("third_down_pct", "3rd down conversion", 46, 38, "%")],
    ))
    mid = "demo-af-live-1"
    add(MatchRecord(
        _match(mid, Sport.AMERICAN_FOOTBALL, af, "demo-af-tbl", "demo-af-gfc", _minutes_ago(anchor, 95),
               MatchStatus.LIVE, (17, 14), clock="08:41", period_label="Q3",
               period_scores=[PeriodScore("Q1", 7, 7), PeriodScore("Q2", 10, 7), PeriodScore("Q3", 0, 0)],
               situation="2nd & 6 at GFC 41", has_statistics=True, round="Week 13"),
        events=[
            _ev(mid, 1, EventType.TOUCHDOWN, H, "Q1 10:02", 298, p("demo-af-tbl", 1), points=6, period="Q1"),
            _ev(mid, 2, EventType.EXTRA_POINT, H, "Q1 10:02", 299, p("demo-af-tbl", 5), points=1, period="Q1"),
            _ev(mid, 3, EventType.TOUCHDOWN, A, "Q1 01:15", 825, p("demo-af-gfc", 2), points=6, period="Q1"),
            _ev(mid, 4, EventType.EXTRA_POINT, A, "Q1 01:15", 826, p("demo-af-gfc", 5), points=1, period="Q1"),
            _ev(mid, 5, EventType.FIELD_GOAL, H, "Q2 07:30", 1350, p("demo-af-tbl", 5), points=3, period="Q2"),
            _ev(mid, 6, EventType.TOUCHDOWN, H, "Q2 00:22", 1778, p("demo-af-tbl", 3), points=6, period="Q2"),
            _ev(mid, 7, EventType.EXTRA_POINT, H, "Q2 00:22", 1779, p("demo-af-tbl", 5), points=1, period="Q2"),
            _ev(mid, 8, EventType.TOUCHDOWN, A, "Q2 00:03", 1797, p("demo-af-gfc", 3), points=6, period="Q2"),
            _ev(mid, 9, EventType.EXTRA_POINT, A, "Q2 00:03", 1798, p("demo-af-gfc", 5), points=1, period="Q2"),
        ],
        stats=[StatLine("total_yards", "Total yards", 301, 255), StatLine("passing_yards", "Passing yards", 188, 201),
               StatLine("rushing_yards", "Rushing yards", 113, 54), StatLine("turnovers", "Turnovers", 0, 1),
               StatLine("third_down_pct", "3rd down conversion", None, None, "%")],
    ))
    add(MatchRecord(_match("demo-af-n1", Sport.AMERICAN_FOOTBALL, af, "demo-af-lsh", "demo-af-tbl",
                           _day(anchor, 2, 20, 15), MatchStatus.SCHEDULED, round="Week 14")))

    # ---- Basketball ------------------------------------------------------
    bb = "demo-bb-league"
    add(MatchRecord(
        _match("demo-bb-y1", Sport.BASKETBALL, bb, "demo-bb-cno", "demo-bb-dlp", _day(anchor, -1, 17, 30),
               MatchStatus.FINISHED, (108, 101), clock="Final", period_label="Final",
               period_scores=[PeriodScore("Q1", 27, 24), PeriodScore("Q2", 25, 30),
                              PeriodScore("Q3", 31, 22), PeriodScore("Q4", 25, 25)],
               has_statistics=True),
        stats=[StatLine("fg_pct", "Field goal %", 48.9, 44.1, "%"), StatLine("three_made", "3-pointers made", 14, 11),
               StatLine("rebounds", "Rebounds", 46, 39), StatLine("assists", "Assists", 27, 21),
               StatLine("turnovers", "Turnovers", 11, 15)],
    ))
    add(MatchRecord(
        _match("demo-bb-live-1", Sport.BASKETBALL, bb, "demo-bb-upv", "demo-bb-hbk", _minutes_ago(anchor, 70),
               MatchStatus.BREAK, (52, 49), clock="HT", period_label="Half-time",
               period_scores=[PeriodScore("Q1", 24, 26), PeriodScore("Q2", 28, 23)], has_statistics=True),
        stats=[StatLine("fg_pct", "Field goal %", 47.5, 45.0, "%"), StatLine("three_made", "3-pointers made", 6, 7),
               StatLine("rebounds", "Rebounds", 24, 19), StatLine("assists", "Assists", 12, 10),
               StatLine("turnovers", "Turnovers", None, None)],
    ))
    add(MatchRecord(_match("demo-bb-n1", Sport.BASKETBALL, bb, "demo-bb-dlp", "demo-bb-upv",
                           _day(anchor, 1, 23, 30), MatchStatus.SCHEDULED)))

    # ---- Ice hockey ------------------------------------------------------
    ih = "demo-ih-league"
    mid = "demo-ih-y1"
    add(MatchRecord(
        _match(mid, Sport.ICE_HOCKEY, ih, "demo-ih-fvl", "demo-ih-ilp", _day(anchor, -1, 18, 0),
               MatchStatus.FINISHED, (3, 2), clock="Final/OT", period_label="Final (OT)",
               period_scores=[PeriodScore("P1", 1, 0), PeriodScore("P2", 0, 2), PeriodScore("P3", 1, 0),
                              PeriodScore("OT", 1, 0)], has_statistics=True),
        events=[
            _ev(mid, 1, EventType.POWER_PLAY_GOAL, H, "P1 12:40", 760, p("demo-ih-fvl", 3), p("demo-ih-fvl", 4)),
            _ev(mid, 2, EventType.GOAL, A, "P2 03:10", 1390, p("demo-ih-ilp", 4)),
            _ev(mid, 3, EventType.GOAL, A, "P2 15:55", 2155, p("demo-ih-ilp", 5)),
            _ev(mid, 4, EventType.POWER_PLAY_GOAL, H, "P3 18:01", 3481, p("demo-ih-fvl", 5)),
            _ev(mid, 5, EventType.GOAL, H, "OT 02:47", 3767, p("demo-ih-fvl", 3), detail="Overtime winner"),
        ],
        stats=[StatLine("shots_on_goal", "Shots on goal", 34, 28), StatLine("power_play", "Power-play goals", 2, 0),
               StatLine("faceoff_pct", "Faceoffs won", 53, 47, "%"), StatLine("hits", "Hits", 21, 25)],
    ))
    add(MatchRecord(
        _match("demo-ih-live-1", Sport.ICE_HOCKEY, ih, "demo-ih-smr", "demo-ih-cdb", _minutes_ago(anchor, 88),
               MatchStatus.BREAK, (2, 1), clock="INT", period_label="2nd intermission",
               period_scores=[PeriodScore("P1", 1, 1), PeriodScore("P2", 1, 0)], has_statistics=True),
        stats=[StatLine("shots_on_goal", "Shots on goal", 22, 17), StatLine("power_play", "Power-play goals", 1, 0),
               StatLine("faceoff_pct", "Faceoffs won", 49, 51, "%"), StatLine("hits", "Hits", None, None)],
    ))
    add(MatchRecord(_match("demo-ih-n1", Sport.ICE_HOCKEY, ih, "demo-ih-ilp", "demo-ih-smr",
                           _day(anchor, 1, 0, 30), MatchStatus.SCHEDULED)))

    # ---- Tennis ----------------------------------------------------------
    tn = "demo-tn-open"
    add(MatchRecord(
        _match("demo-tn-y1", Sport.TENNIS, tn, "demo-tn-amw", "demo-tn-rta", _day(anchor, -1, 11, 0),
               MatchStatus.FINISHED, (2, 0), clock=None, period_label="Final",
               period_scores=[PeriodScore("Set 1", 6, 4), PeriodScore("Set 2", 7, 6, "7", "5")],
               has_statistics=True, round="Quarter-final"),
        stats=[StatLine("aces", "Aces", 9, 4), StatLine("double_faults", "Double faults", 2, 5),
               StatLine("first_serve_pct", "1st serve in", 66, 58, "%"),
               StatLine("break_points_won", "Break points won", 2, 1)],
    ))
    add(MatchRecord(
        _match("demo-tn-live-1", Sport.TENNIS, tn, "demo-tn-sli", "demo-tn-lok", _minutes_ago(anchor, 64),
               MatchStatus.LIVE, (1, 0), clock=None, period_label="Set 2",
               period_scores=[PeriodScore("Set 1", 6, 4), PeriodScore("Set 2", 3, 5)],
               situation="Okafor serving · 30–15", has_statistics=True, round="Quarter-final"),
        stats=[StatLine("aces", "Aces", 5, 3), StatLine("double_faults", "Double faults", 1, 2),
               StatLine("first_serve_pct", "1st serve in", 61, 70, "%"),
               StatLine("break_points_won", "Break points won", 1, 2)],
    ))
    add(MatchRecord(_match("demo-tn-n1", Sport.TENNIS, tn, "demo-tn-amw", "demo-tn-lok",
                           _day(anchor, 1, 13, 0), MatchStatus.SCHEDULED, round="Semi-final")))

    # ---- Cricket ---------------------------------------------------------
    ck = "demo-ck-series"
    mid = "demo-ck-y1"
    add(MatchRecord(
        _match(mid, Sport.CRICKET, ck, "demo-ck-rvf", "demo-ck-cmr", _day(anchor, -1, 13, 30),
               MatchStatus.FINISHED, (168, 151), clock=None, period_label="Result",
               period_scores=[PeriodScore("Falcons innings", 168, None, "168/6 (20 ov)", None),
                              PeriodScore("Mariners innings", None, 151, None, "151/9 (20 ov)")],
               status_detail="Rift Valley Falcons won by 17 runs", has_statistics=True),
        events=[
            _ev(mid, 1, EventType.WICKET, A, "Ov 2.4", 16, p("demo-ck-cmr", 0), detail="c Kamau b Holm"),
            _ev(mid, 2, EventType.WICKET, A, "Ov 17.1", 103, p("demo-ck-cmr", 3), detail="b Otieno"),
        ],
        stats=[StatLine("fours", "Fours", 14, 11), StatLine("sixes", "Sixes", 6, 4),
               StatLine("extras", "Extras", 9, 12), StatLine("run_rate", "Run rate", 8.4, 7.55)],
    ))
    add(MatchRecord(
        _match("demo-ck-live-1", Sport.CRICKET, ck, "demo-ck-hll", "demo-ck-lkf", _minutes_ago(anchor, 150),
               MatchStatus.LIVE, (172, 127), clock="Ov 16.2", period_label="2nd innings",
               period_scores=[PeriodScore("Lions innings", 172, None, "172/5 (20 ov)", None),
                              PeriodScore("Kingfishers innings", None, 127, None, "127/4 (16.2 ov)")],
               situation="Kingfishers need 46 runs from 22 balls", has_statistics=True),
        events=[
            _ev("demo-ck-live-1", 1, EventType.WICKET, H, "Ov 4.3", 27, p("demo-ck-hll", 1), detail="lbw b Rahman"),
            _ev("demo-ck-live-1", 2, EventType.WICKET, A, "Ov 9.5", 59, p("demo-ck-lkf", 0), detail="c & b Holm"),
        ],
        stats=[StatLine("fours", "Fours", 15, 10), StatLine("sixes", "Sixes", 7, 3),
               StatLine("extras", "Extras", 8, None), StatLine("run_rate", "Run rate", 8.6, 7.78)],
    ))
    add(MatchRecord(_match("demo-ck-n1", Sport.CRICKET, ck, "demo-ck-lkf", "demo-ck-rvf",
                           _day(anchor, 2, 14, 0), MatchStatus.SCHEDULED)))
    return records


# --------------------------------------------------------------------------- scripts


def _football_script() -> list[tuple[str, Callable[[MatchRecord], None]]]:
    mid = "demo-fb-live-1"
    p = player_name

    def goal_away(r: MatchRecord) -> None:
        r.match.clock = "41'"
        r.match.score = Score(1, 1)
        r.events.append(_ev(mid, 10, EventType.GOAL, A, "41'", 41 * 60, p("demo-fb-nbr", 9), p("demo-fb-nbr", 7)))

    def resend(r: MatchRecord) -> None:
        # The provider retries the same payload and repeats one event inside it.
        r.resend_duplicate_of = f"{mid}-e10"

    def half_time(r: MatchRecord) -> None:
        r.resend_duplicate_of = None
        r.match.status, r.match.clock, r.match.period_label = MatchStatus.BREAK, "HT", "Half-time"
        r.match.period_scores = [PeriodScore("1st half", 1, 1)]
        r.events.append(_ev(mid, 11, EventType.PERIOD_END, None, "45+2'", 47 * 60, detail="Half-time"))

    def goal_home(r: MatchRecord) -> None:
        r.match.status, r.match.clock, r.match.period_label = MatchStatus.LIVE, "58'", "2nd half"
        r.match.score = Score(2, 1)
        r.match.period_scores = [PeriodScore("1st half", 1, 1), PeriodScore("2nd half", 1, 0)]
        r.events.append(_ev(mid, 12, EventType.GOAL, H, "58'", 58 * 60, p("demo-fb-pwc", 9), p("demo-fb-pwc", 7)))

    def var_disallow(r: MatchRecord) -> None:
        # Like most feeds, the provider simply drops the goal and corrects the score.
        r.events = [e for e in r.events if e.id != f"{mid}-e12"]
        r.match.clock, r.match.score = "60'", Score(1, 1)
        r.match.period_scores = [PeriodScore("1st half", 1, 1), PeriodScore("2nd half", 0, 0)]
        r.events.append(_ev(mid, 13, EventType.VAR_DECISION, H, "60'", 60 * 60,
                            detail=f"Goal by {p('demo-fb-pwc', 9)} ruled out for offside after VAR review"))

    def red_card(r: MatchRecord) -> None:
        r.match.clock = "63'"
        r.events.append(_ev(mid, 14, EventType.RED_CARD, A, "63'", 63 * 60, p("demo-fb-nbr", 4),
                            detail="Serious foul play"))

    def winner(r: MatchRecord) -> None:
        r.match.clock, r.match.score = "77'", Score(2, 1)
        r.match.period_scores = [PeriodScore("1st half", 1, 1), PeriodScore("2nd half", 1, 0)]
        r.events.append(_ev(mid, 15, EventType.GOAL, H, "77'", 77 * 60, p("demo-fb-pwc", 8), p("demo-fb-pwc", 10)))

    def full_time(r: MatchRecord) -> None:
        r.match.status, r.match.clock, r.match.period_label = MatchStatus.FINISHED, "FT", "Full time"
        r.events.append(_ev(mid, 16, EventType.MATCH_END, None, "90+4'", 94 * 60))

    return [
        ("Goal for Northbridge Rovers (1–1)", goal_away),
        ("Provider re-sends the last update with a duplicated event (should not alert again)", resend),
        ("Half-time", half_time),
        ("Goal for Portwell City (2–1)", goal_home),
        ("VAR rules out Portwell's goal – score corrected to 1–1", var_disallow),
        ("Red card for Northbridge Rovers", red_card),
        ("Goal for Portwell City (2–1)", winner),
        ("Full time: Portwell City 2–1 Northbridge Rovers", full_time),
    ]


def _gridiron_script() -> list[tuple[str, Callable[[MatchRecord], None]]]:
    mid = "demo-af-live-1"
    p = player_name

    def _quarters(r: MatchRecord, q3: tuple[int, int], q4: tuple[int, int] | None = None) -> None:
        r.match.period_scores = [PeriodScore("Q1", 7, 7), PeriodScore("Q2", 10, 7), PeriodScore("Q3", *q3)]
        if q4 is not None:
            r.match.period_scores.append(PeriodScore("Q4", *q4))

    def touchdown(r: MatchRecord) -> None:
        r.match.clock, r.match.situation, r.match.score = "05:12", "Kickoff", Score(24, 14)
        _quarters(r, (7, 0))
        r.events.append(_ev(mid, 20, EventType.TOUCHDOWN, H, "Q3 05:12", 2388, p("demo-af-tbl", 2),
                            points=6, period="Q3", detail="12-yard run"))
        r.events.append(_ev(mid, 21, EventType.EXTRA_POINT, H, "Q3 05:12", 2389, p("demo-af-tbl", 5),
                            points=1, period="Q3"))

    def overturned(r: MatchRecord) -> None:
        # This provider style marks events as reversed instead of deleting them.
        reason = "Overturned on replay review – runner down at the 1"
        r.events = [replace(e, retracted=True, retraction_reason=reason)
                    if e.id in (f"{mid}-e20", f"{mid}-e21") else e for e in r.events]
        r.match.score, r.match.situation = Score(17, 14), "1st & goal at GFC 1"
        _quarters(r, (0, 0))

    def field_goal(r: MatchRecord) -> None:
        r.match.clock, r.match.score, r.match.situation = "01:02", Score(20, 14), "Kickoff"
        _quarters(r, (3, 0))
        r.events.append(_ev(mid, 22, EventType.FIELD_GOAL, H, "Q3 01:02", 2638, p("demo-af-tbl", 5),
                            points=3, period="Q3", detail="19-yard field goal"))

    def away_td(r: MatchRecord) -> None:
        r.match.clock, r.match.period_label, r.match.score = "02:10", "Q4", Score(20, 21)
        r.match.situation = "Kickoff"
        _quarters(r, (3, 0), (0, 7))
        r.events.append(_ev(mid, 23, EventType.TOUCHDOWN, A, "Q4 02:10", 3470, p("demo-af-gfc", 2),
                            points=6, period="Q4", detail="34-yard pass"))
        r.events.append(_ev(mid, 24, EventType.EXTRA_POINT, A, "Q4 02:10", 3471, p("demo-af-gfc", 5),
                            points=1, period="Q4"))

    def final(r: MatchRecord) -> None:
        r.match.status, r.match.clock, r.match.period_label, r.match.situation = (
            MatchStatus.FINISHED, "Final", "Final", None)

    return [
        ("Touchdown Timber Bay (24–14)", touchdown),
        ("Touchdown overturned on review – score corrected to 17–14", overturned),
        ("Field goal Timber Bay (20–14)", field_goal),
        ("Touchdown Granite Falls (20–21)", away_td),
        ("Final: Timber Bay 20–21 Granite Falls", final),
    ]


SCRIPTS: dict[str, Callable[[], list[tuple[str, Callable[[MatchRecord], None]]]]] = {
    "demo-fb-live-1": _football_script,
    "demo-af-live-1": _gridiron_script,
}


# --------------------------------------------------------------------------- provider


class DemoProvider:
    name = "demo"
    is_demo = True

    def __init__(self, clock: Clock = utc_now):
        self._clock = clock
        self._lock = threading.RLock()
        self.reset()

    # ---- demo controls ---------------------------------------------------

    def reset(self) -> None:
        with self._lock:
            self._anchor = self._clock()
            self._records = build_records(self._anchor)
            self._script_pos: dict[str, int] = {}
            self._sequence = 0
            self._players = self._build_players()

    def scripted_matches(self) -> list[str]:
        return list(SCRIPTS)

    def advance(self, match_id: str) -> dict:
        with self._lock:
            if match_id not in SCRIPTS:
                raise NotSupported(f"No demo script for {match_id}")
            steps = SCRIPTS[match_id]()
            pos = self._script_pos.get(match_id, 0)
            if pos >= len(steps):
                return {"match_id": match_id, "step": pos, "total": len(steps),
                        "description": "Script finished – reset demo to replay", "done": True}
            description, apply = steps[pos]
            record = self._records[match_id]
            apply(record)
            self._sequence += 1
            record.match.provider_updated_at = self._anchor + timedelta(seconds=self._sequence)
            self._script_pos[match_id] = pos + 1
            return {"match_id": match_id, "step": pos + 1, "total": len(steps),
                    "description": description, "done": pos + 1 >= len(steps)}

    # ---- provider interface ----------------------------------------------

    def capabilities(self) -> list[SportCapabilities]:
        full = {f: "available" for f in (
            "fixtures", "live_scores", "events", "statistics", "standings", "leaders",
            "squads", "player_stats", "news")}
        caps = []
        for sport in Sport:
            features = dict(full)
            features["lineups"] = "available" if sport == Sport.FOOTBALL else "unavailable"
            features["commentary"] = "partial" if sport == Sport.FOOTBALL else "unavailable"
            features["highlights"] = "partial" if sport == Sport.FOOTBALL else "unavailable"
            features["webhooks"] = "available"
            if sport == Sport.TENNIS:
                features["standings"] = "unavailable"
                features["leaders"] = "unavailable"
                features["squads"] = "unavailable"
            comps = tuple(c.id for c in data.COMPETITIONS if c.sport == sport)
            caps.append(SportCapabilities(sport, features, comps,
                                          "Demo data: fictional teams and scripted events."))
        return caps

    def competitions(self) -> list[Competition]:
        return list(data.COMPETITIONS)

    def fixtures(self, start_utc, end_utc, sports=None) -> list[Match]:
        with self._lock:
            return [
                replace(r.match) for r in self._records.values()
                if start_utc <= r.match.start_time_utc < end_utc
                and (not sports or r.match.sport in sports)
            ]

    def competition_matches(self, competition_id, start_utc, end_utc) -> list[Match]:
        return [m for m in self.fixtures(start_utc, end_utc) if m.competition_id == competition_id]

    def team_matches(self, team_id, start_utc, end_utc) -> list[Match]:
        return [m for m in self.fixtures(start_utc, end_utc) if team_id in (m.home_team_id, m.away_team_id)]

    def live_snapshots(self) -> list[Snapshot]:
        with self._lock:
            ids = [mid for mid, r in self._records.items() if r.match.status.is_active]
        return [self.match_snapshot(mid) for mid in ids]

    def _record(self, match_id: str) -> MatchRecord:
        record = self._records.get(match_id)
        if record is None:
            raise ProviderError(f"Unknown demo match {match_id}")
        return record

    def match_snapshot(self, match_id: str) -> Snapshot:
        with self._lock:
            r = self._record(match_id)
            events = list(r.events)
            if r.resend_duplicate_of:
                events += [e for e in r.events if e.id == r.resend_duplicate_of]
            return Snapshot(replace(r.match, score=r.match.score,
                                    period_scores=list(r.match.period_scores)), events, complete=True)

    def match_detail(self, match_id: str) -> MatchDetail:
        with self._lock:
            r = self._record(match_id)
            return MatchDetail(replace(r.match), list(r.events),
                               list(r.stats) if r.stats is not None else None,
                               list(r.lineups) if r.lineups is not None else None,
                               list(r.highlights))

    def commentary(self, match_id: str) -> list[CommentaryEntry] | None:
        with self._lock:
            r = self._record(match_id)
            return list(r.commentary) if r.commentary is not None else None

    def standings(self, competition_id: str) -> Standings | None:
        comp = data.COMPETITIONS_BY_ID.get(competition_id)
        if comp is None or comp.sport == Sport.TENNIS or comp.kind == "cup":
            return None
        base = _BASE_TABLES[competition_id]
        live = [r.match for r in self._records.values()
                if r.match.competition_id == competition_id and r.match.status.is_active]
        rows = _apply_live(comp.sport, base, live)
        return Standings(competition_id, tuple(rows), self._anchor, live=bool(live))

    def leaders(self, competition_id: str) -> list[Leaders]:
        comp = data.COMPETITIONS_BY_ID.get(competition_id)
        if comp is None:
            return []
        categories = _LEADER_CATEGORIES.get(comp.sport, [])
        players = [pl for pl in self._players.values()
                   if pl.team_id and competition_id in data.TEAMS_BY_ID[pl.team_id].competition_ids]
        result = []
        for key, label in categories:
            ranked = sorted((pl for pl in players if pl.season_stats.get(key) is not None),
                            key=lambda pl: (-(pl.season_stats[key] or 0), pl.name))[:5]
            entries = tuple(
                LeaderEntry(i + 1, pl.id, pl.name, pl.team_id, data.TEAMS_BY_ID[pl.team_id or ""].name,
                            pl.season_stats[key])
                for i, pl in enumerate(ranked))
            result.append(Leaders(competition_id, key, label, entries))
        return result

    def team(self, team_id: str) -> Team | None:
        return data.TEAMS_BY_ID.get(team_id)

    def squad(self, team_id: str) -> list[Player]:
        return [pl for pl in self._players.values() if pl.team_id == team_id]

    def player(self, player_id: str) -> Player | None:
        return self._players.get(player_id)

    def player_performances(self, player_id: str) -> list[PlayerPerformance]:
        pl = self._players.get(player_id)
        if pl is None or pl.team_id is None:
            return []
        out = []
        with self._lock:
            for r in sorted(self._records.values(), key=lambda x: x.match.start_time_utc, reverse=True):
                m = r.match
                if m.status != MatchStatus.FINISHED or pl.team_id not in (m.home_team_id, m.away_team_id):
                    continue
                opponent_id = m.away_team_id if m.home_team_id == pl.team_id else m.home_team_id
                mine = [e for e in r.events if e.player_name == pl.name and not e.retracted]
                assists = [e for e in r.events if e.assist_player_name == pl.name and not e.retracted]
                scored = sum(1 for e in mine if e.type in (EventType.GOAL, EventType.PENALTY_GOAL,
                                                           EventType.POWER_PLAY_GOAL, EventType.TOUCHDOWN))
                stats: dict[str, int | None] = {"scored": scored, "assists": len(assists)}
                if pl.sport == Sport.FOOTBALL:
                    stats["minutes"] = None  # not in the demo feed: shown as "Unavailable"
                summary = f"{scored} scored, {len(assists)} assists"
                out.append(PlayerPerformance(m.id, m.start_time_utc, data.TEAMS_BY_ID[opponent_id].name,
                                             m.competition_id, stats, summary))
        return out[:5]

    def search(self, query: str) -> SearchResults:
        q = query.strip().lower()
        if len(q) < 2:
            return SearchResults()
        return SearchResults(
            competitions=[c for c in data.COMPETITIONS if q in c.name.lower()],
            teams=[t for t in data.TEAMS if q in t.name.lower() or q == t.short_name.lower()],
            players=sorted((pl for pl in self._players.values() if q in pl.name.lower()),
                           key=lambda pl: pl.name)[:20],
        )

    def news(self) -> list[NewsItem]:
        items = []
        for key, kind, title, summary, hours, teams, comps, sport in data.NEWS:
            items.append(NewsItem(
                id=f"demo-news-{key}", title=title, summary=summary,
                source_name="StatsMatchFocus Demo Desk",
                url=f"https://example.com/statsmatchfocus-demo/news/{key}",
                published_at=(self._anchor - timedelta(hours=hours)).replace(second=0, microsecond=0),
                kind=kind, team_ids=teams, competition_ids=comps, sport=sport, is_demo=True))
        return items

    def parse_webhook(self, headers: Mapping[str, str], body: bytes) -> list[Snapshot]:
        """Demo webhooks are "something changed" pings: ``{"match_ids": [...]}``."""
        try:
            payload = json.loads(body.decode("utf-8"))
            ids = payload["match_ids"]
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError("Malformed demo webhook body") from exc
        return [self.match_snapshot(mid) for mid in ids]

    # ---- internals -------------------------------------------------------

    def _build_players(self) -> dict[str, Player]:
        players: dict[str, Player] = {}
        for team in data.TEAMS:
            if team.sport == Sport.TENNIS:
                players[team.id] = Player(team.id, Sport.TENNIS, team.name, team.id, "Singles",
                                          "Demo Republic", None, 1999 + len(team.name) % 6,
                                          {"matches_won": 18 + len(team.name) % 7,
                                           "matches_lost": 6 + len(team.name) % 4,
                                           "aces": 140 + len(team.name) * 3,
                                           "ranking": None}, True)
                continue
            positions = data.POSITIONS[team.sport]
            h = sum(ord(c) for c in team.id)
            for i, pos in enumerate(positions):
                pid = f"{team.id}-p{i}"
                players[pid] = Player(pid, team.sport, player_name(team.id, i), team.id, pos,
                                      "Demo Republic", i + 1, 1994 + (h + i) % 12,
                                      _season_stats(team.sport, pos, h + i * 13), True)
        return players


def _season_stats(sport: Sport, pos: str, seed: int) -> dict[str, float | int | None]:
    s = seed % 17
    if sport == Sport.FOOTBALL:
        attacking = pos in ("FW", "MF")
        return {"appearances": 8 + s % 7, "goals": (s % 9 if pos == "FW" else s % 4) if attacking else s % 2,
                "assists": s % 6 if attacking else s % 3, "yellow_cards": s % 4,
                "minutes": 600 + s * 41, "expected_goals": None}
    if sport == Sport.AMERICAN_FOOTBALL:
        if pos == "QB":
            return {"passing_yards": 2400 + s * 37, "touchdowns": 14 + s % 9, "interceptions": s % 7}
        if pos in ("RB", "WR", "TE"):
            return {"scrimmage_yards": 380 + s * 29, "touchdowns": s % 8}
        if pos == "K":
            return {"field_goals": 14 + s % 9}
        return {"tackles": 30 + s * 3, "sacks": s % 6}
    if sport == Sport.BASKETBALL:
        return {"points": round(6 + s * 1.3, 1), "rebounds": round(2 + s * 0.5, 1), "assists": round(1 + s * 0.4, 1)}
    if sport == Sport.ICE_HOCKEY:
        if pos == "G":
            return {"save_pct": round(0.89 + (s % 5) / 100, 3), "games": 12 + s % 6}
        goals, assists = s % 11, s % 13
        return {"goals": goals, "assists": assists, "points": goals + assists}
    if sport == Sport.CRICKET:
        bowler = pos in ("Bowler", "All-rounder")
        return {"runs": 40 + s * 11 if not pos == "Bowler" else 5 + s, "wickets": s % 12 if bowler else None,
                "strike_rate": round(110 + s * 2.7, 1)}
    return {}


_LEADER_CATEGORIES: dict[Sport, list[tuple[str, str]]] = {
    Sport.FOOTBALL: [("goals", "Top scorers"), ("assists", "Assists")],
    Sport.AMERICAN_FOOTBALL: [("passing_yards", "Passing yards"), ("touchdowns", "Touchdowns")],
    Sport.BASKETBALL: [("points", "Points per game"), ("rebounds", "Rebounds per game")],
    Sport.ICE_HOCKEY: [("points", "Points"), ("goals", "Goals")],
    Sport.CRICKET: [("runs", "Most runs"), ("wickets", "Most wickets")],
}

# team, played, won, drawn (hockey: OT losses; cricket: no result), lost, scored, conceded
_BASE_TABLES: dict[str, list[tuple[str, int, int, int, int, int | None, int | None]]] = {
    "demo-fb-league": [
        ("demo-fb-nbr", 15, 11, 2, 2, 31, 13), ("demo-fb-pwc", 15, 9, 3, 3, 26, 15),
        ("demo-fb-ega", 15, 7, 3, 5, 23, 20), ("demo-fb-rvt", 15, 5, 5, 5, 18, 20),
        ("demo-fb-kiu", 15, 3, 4, 8, 13, 24), ("demo-fb-hmf", 15, 1, 3, 11, 9, 29),
    ],
    "demo-af-league": [
        ("demo-af-tbl", 12, 9, 0, 3, 301, 220), ("demo-af-gfc", 12, 8, 0, 4, 284, 231),
        ("demo-af-pst", 13, 7, 0, 6, 262, 259), ("demo-af-lsh", 13, 1, 0, 12, 180, 317),
    ],
    "demo-bb-league": [
        ("demo-bb-upv", 21, 15, 0, 6, None, None), ("demo-bb-hbk", 21, 14, 0, 7, None, None),
        ("demo-bb-cno", 22, 10, 0, 12, None, None), ("demo-bb-dlp", 22, 4, 0, 18, None, None),
    ],
    "demo-ih-league": [
        ("demo-ih-fvl", 25, 17, 2, 6, 88, 61), ("demo-ih-smr", 24, 13, 3, 8, 77, 66),
        ("demo-ih-ilp", 25, 11, 2, 12, 70, 74), ("demo-ih-cdb", 24, 7, 3, 14, 58, 92),
    ],
    "demo-ck-series": [
        ("demo-ck-rvf", 6, 5, 0, 1, None, None), ("demo-ck-hll", 5, 4, 0, 1, None, None),
        ("demo-ck-lkf", 5, 2, 1, 2, None, None), ("demo-ck-cmr", 6, 0, 1, 5, None, None),
    ],
}


def _points(sport: Sport, won: int, drawn: int) -> int | None:
    if sport == Sport.FOOTBALL:
        return won * 3 + drawn
    if sport in (Sport.ICE_HOCKEY, Sport.CRICKET):
        return won * 2 + drawn
    return None  # NFL / basketball tables rank by win percentage


def _apply_live(sport: Sport, base, live: list[Match]) -> list[StandingRow]:
    """Recalculate the table as if in-progress games ended now (football only)."""
    table = {row[0]: list(row[1:]) for row in base}
    if sport == Sport.FOOTBALL:
        for m in live:
            h, a = m.score.home, m.score.away
            if h is None or a is None:
                continue
            for team, gf, ga in ((m.home_team_id, h, a), (m.away_team_id, a, h)):
                row = table[team]
                row[0] += 1
                row[1] += gf > ga
                row[2] += gf == ga
                row[3] += gf < ga
                row[4] += gf
                row[5] += ga
    rows = []
    for team, (played, won, drawn, lost, scored, conceded) in table.items():
        rows.append([team, played, won, drawn, lost, scored, conceded, _points(sport, won, drawn)])

    def key(r):
        pts = r[7] if r[7] is not None else 0
        pct = r[2] / r[1] if r[1] else 0
        gd = (r[5] or 0) - (r[6] or 0)
        return (-pts, -pct, -gd, -(r[5] or 0), data.TEAMS_BY_ID[r[0]].name)

    rows.sort(key=key)
    return [
        StandingRow(i + 1, r[0], data.TEAMS_BY_ID[r[0]].name, r[1], r[2], r[3], r[4], r[5], r[6], r[7])
        for i, r in enumerate(rows)
    ]
