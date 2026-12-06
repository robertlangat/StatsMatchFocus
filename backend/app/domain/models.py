"""Provider-neutral domain model for StatsMatchFocus.

Every timestamp in this module is a timezone-aware UTC ``datetime``. Clients
receive ISO-8601 strings ending in ``Z`` and convert to the viewer's zone.

Missing data is modelled as ``None`` and is serialised as ``null``; clients
render it as "Unavailable" so it can never be mistaken for zero.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any


class Sport(str, Enum):
    FOOTBALL = "football"
    AMERICAN_FOOTBALL = "american_football"
    BASKETBALL = "basketball"
    ICE_HOCKEY = "ice_hockey"
    TENNIS = "tennis"
    CRICKET = "cricket"


class MatchStatus(str, Enum):
    SCHEDULED = "scheduled"
    LIVE = "live"
    BREAK = "break"  # half-time, intermission, innings break, quarter break
    FINISHED = "finished"
    POSTPONED = "postponed"
    CANCELLED = "cancelled"
    SUSPENDED = "suspended"

    @property
    def is_active(self) -> bool:
        return self in (MatchStatus.LIVE, MatchStatus.BREAK, MatchStatus.SUSPENDED)


class EventType(str, Enum):
    MATCH_START = "match_start"
    PERIOD_START = "period_start"
    PERIOD_END = "period_end"
    MATCH_END = "match_end"
    GOAL = "goal"
    OWN_GOAL = "own_goal"
    PENALTY_GOAL = "penalty_goal"
    YELLOW_CARD = "yellow_card"
    RED_CARD = "red_card"
    SUBSTITUTION = "substitution"
    VAR_DECISION = "var_decision"
    TOUCHDOWN = "touchdown"
    FIELD_GOAL = "field_goal"
    SAFETY = "safety"
    EXTRA_POINT = "extra_point"
    TWO_POINT = "two_point_conversion"
    WICKET = "wicket"
    BOUNDARY = "boundary"
    SET_WON = "set_won"
    BREAK_OF_SERVE = "break_of_serve"
    POWER_PLAY_GOAL = "power_play_goal"
    PENALTY = "penalty"  # hockey/NFL penalty, not a football penalty kick
    BASKET = "basket"
    STATUS_CHANGE = "status_change"


SCORING_EVENTS = {
    EventType.GOAL,
    EventType.OWN_GOAL,
    EventType.PENALTY_GOAL,
    EventType.POWER_PLAY_GOAL,
    EventType.TOUCHDOWN,
    EventType.FIELD_GOAL,
    EventType.SAFETY,
}


class Side(str, Enum):
    HOME = "home"
    AWAY = "away"


@dataclass(frozen=True)
class Competition:
    id: str
    sport: Sport
    name: str
    country: str | None = None
    kind: str = "league"  # league | cup | international | tour
    season: str | None = None
    is_demo: bool = False


@dataclass(frozen=True)
class Team:
    id: str
    sport: Sport
    name: str
    short_name: str
    country: str | None = None
    competition_ids: tuple[str, ...] = ()
    is_demo: bool = False


@dataclass(frozen=True)
class Player:
    id: str
    sport: Sport
    name: str
    team_id: str | None
    position: str | None = None
    nationality: str | None = None
    shirt_number: int | None = None
    birth_year: int | None = None
    # Season statistics keyed by stat key; None values mean "Unavailable".
    season_stats: dict[str, float | int | None] = field(default_factory=dict)
    is_demo: bool = False


@dataclass(frozen=True)
class Score:
    home: int | None
    away: int | None


@dataclass(frozen=True)
class PeriodScore:
    """Score for one period: half, quarter, period, set or innings."""

    label: str  # "Q1", "1st", "P2", "Set 3", "1st inns"
    home: int | None
    away: int | None
    # Optional extra detail, e.g. tennis tiebreak points or cricket "245/7 (50 ov)".
    home_detail: str | None = None
    away_detail: str | None = None


@dataclass
class Match:
    id: str
    sport: Sport
    competition_id: str
    home_team_id: str
    away_team_id: str
    start_time_utc: datetime
    status: MatchStatus
    score: Score = field(default_factory=lambda: Score(None, None))
    period_scores: list[PeriodScore] = field(default_factory=list)
    clock: str | None = None  # "67'", "08:41", "Over 32.4"
    period_label: str | None = None  # "2nd half", "Q3", "P2", "Set 2", "2nd innings"
    status_detail: str | None = None  # human text, e.g. "Postponed – waterlogged pitch"
    # Sport-specific live situation: "Okafor serving · 30-15",
    # "Falcons need 42 from 30 balls", "3rd & 7 at GFC 35", "Power play – Lynx".
    situation: str | None = None
    original_start_time_utc: datetime | None = None  # set when rescheduled
    venue: str | None = None
    round: str | None = None
    has_commentary: bool = False
    has_lineups: bool = False
    has_statistics: bool = False
    audio: "AudioSource | None" = None
    is_demo: bool = False
    provider_updated_at: datetime | None = None
    # Display names carried with the fixture so list screens need no extra calls.
    home_name: str | None = None
    away_name: str | None = None
    home_short: str | None = None
    away_short: str | None = None
    competition_name: str | None = None

    @property
    def is_rescheduled(self) -> bool:
        return (
            self.original_start_time_utc is not None
            and self.original_start_time_utc != self.start_time_utc
        )


@dataclass(frozen=True)
class AudioSource:
    """An authorised audio stream supplied by a rights holder."""

    url: str
    label: str  # shown verbatim, e.g. "Club radio commentary (authorised)"
    rights_holder: str


@dataclass(frozen=True)
class MatchEvent:
    id: str  # provider event id, or a stable fingerprint when the provider has none
    match_id: str
    type: EventType
    side: Side | None
    period: str | None
    clock: str | None  # "45+2'", "Q3 04:12"
    sort_key: int  # monotonic ordering inside the match (seconds of play or sequence)
    player_id: str | None = None
    player_name: str | None = None
    assist_player_name: str | None = None
    detail: str | None = None
    points: int | None = None
    retracted: bool = False
    retraction_reason: str | None = None
    revision: int = 1


@dataclass(frozen=True)
class StatLine:
    key: str
    label: str
    home: float | int | None
    away: float | int | None
    unit: str | None = None  # "%" for possession


@dataclass(frozen=True)
class LineupPlayer:
    player_id: str | None
    name: str
    number: int | None
    position: str | None
    captain: bool = False


@dataclass(frozen=True)
class Lineup:
    side: Side
    formation: str | None
    starters: tuple[LineupPlayer, ...]
    bench: tuple[LineupPlayer, ...]
    coach: str | None
    confirmed: bool
    updated_at: datetime | None = None


@dataclass(frozen=True)
class StandingRow:
    position: int
    team_id: str
    team_name: str
    played: int | None
    won: int | None
    drawn: int | None
    lost: int | None
    scored: int | None
    conceded: int | None
    points: int | None
    form: str | None = None
    group: str | None = None


@dataclass(frozen=True)
class Standings:
    competition_id: str
    rows: tuple[StandingRow, ...]
    updated_at: datetime | None
    live: bool = False  # recalculated with in-progress scores


@dataclass(frozen=True)
class LeaderEntry:
    rank: int
    player_id: str | None
    player_name: str
    team_id: str | None
    team_name: str | None
    value: float | int | None


@dataclass(frozen=True)
class Leaders:
    competition_id: str
    category: str  # "goals", "assists", "points", "wickets", "passing_yards"
    label: str
    entries: tuple[LeaderEntry, ...]


@dataclass(frozen=True)
class CommentaryEntry:
    id: str
    match_id: str
    clock: str | None
    sort_key: int
    text: str
    source: str  # "Derived from match events" or the licensed provider's name
    event_id: str | None = None
    retracted: bool = False


@dataclass(frozen=True)
class NewsItem:
    id: str
    title: str
    summary: str | None
    source_name: str
    url: str
    published_at: datetime
    kind: str  # headline | preview | review | transfer | analysis
    team_ids: tuple[str, ...] = ()
    competition_ids: tuple[str, ...] = ()
    sport: Sport | None = None
    is_demo: bool = False


@dataclass(frozen=True)
class Highlight:
    id: str
    match_id: str
    title: str
    url: str
    rights_holder: str
    kind: str = "link"  # link | embed


@dataclass
class MatchDetail:
    match: Match
    events: list[MatchEvent] = field(default_factory=list)
    statistics: list[StatLine] | None = None  # None: provider has no stats for this match
    lineups: list[Lineup] | None = None
    highlights: list[Highlight] = field(default_factory=list)


def json_safe(value: Any) -> Any:
    """Convert dataclasses, enums and datetimes into JSON-compatible values."""
    from dataclasses import fields, is_dataclass

    from .timeutil import to_iso_utc

    if value is None or isinstance(value, (str, int, float, bool)):
        if isinstance(value, Enum):
            return value.value
        return value
    if isinstance(value, Enum):
        return value.value
    if isinstance(value, datetime):
        return to_iso_utc(value)
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: json_safe(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, dict):
        return {str(k): json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [json_safe(v) for v in value]
    raise TypeError(f"Cannot serialise {type(value)!r}")
