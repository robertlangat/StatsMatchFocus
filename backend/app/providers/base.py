"""The contract every sports data source implements.

The API layer, poller and notification pipeline only talk to this interface,
so swapping the deterministic demo feed for a paid provider is a config change.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Mapping, Protocol, runtime_checkable

from ..domain.match_state import Snapshot
from ..domain.models import (
    CommentaryEntry,
    Competition,
    Leaders,
    MatchDetail,
    Match,
    NewsItem,
    Player,
    Sport,
    Standings,
    Team,
)


class ProviderError(Exception):
    """The provider failed; callers should serve cached data marked stale."""


class RateLimited(ProviderError):
    def __init__(self, message: str, retry_after_seconds: float | None = None):
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


class NotSupported(ProviderError):
    """The provider (or the current plan) does not offer this feature."""


FEATURES = (
    "fixtures",
    "live_scores",
    "events",
    "lineups",
    "statistics",
    "standings",
    "leaders",
    "commentary",
    "squads",
    "player_stats",
    "highlights",
    "news",
    "webhooks",
)


@dataclass(frozen=True)
class SportCapabilities:
    sport: Sport
    # feature -> "available" | "partial" | "unavailable"
    features: Mapping[str, str]
    competitions: tuple[str, ...] = ()
    notes: str | None = None

    def supports(self, feature: str) -> bool:
        return self.features.get(feature, "unavailable") != "unavailable"


@dataclass
class SearchResults:
    competitions: list[Competition] = field(default_factory=list)
    teams: list[Team] = field(default_factory=list)
    players: list[Player] = field(default_factory=list)


@dataclass(frozen=True)
class PlayerPerformance:
    match_id: str
    date_utc: datetime
    opponent: str
    competition_id: str
    # stat key -> value; None means the provider did not report it.
    stats: Mapping[str, float | int | None]
    summary: str


@runtime_checkable
class SportsDataProvider(Protocol):
    name: str
    is_demo: bool

    def capabilities(self) -> list[SportCapabilities]: ...

    def competitions(self) -> list[Competition]: ...

    def fixtures(
        self, start_utc: datetime, end_utc: datetime, sports: set[Sport] | None = None
    ) -> list[Match]: ...

    def competition_matches(
        self, competition_id: str, start_utc: datetime, end_utc: datetime
    ) -> list[Match]: ...

    def team_matches(self, team_id: str, start_utc: datetime, end_utc: datetime) -> list[Match]: ...

    def live_snapshots(self) -> list[Snapshot]:
        """Every in-progress match with its events, in as few calls as possible."""
        ...

    def match_snapshot(self, match_id: str) -> Snapshot: ...

    def match_detail(self, match_id: str) -> MatchDetail: ...

    def commentary(self, match_id: str) -> list[CommentaryEntry] | None:
        """Licensed commentary, or ``None`` when the provider has no feed."""
        ...

    def standings(self, competition_id: str) -> Standings | None: ...

    def leaders(self, competition_id: str) -> list[Leaders]: ...

    def team(self, team_id: str) -> Team | None: ...

    def squad(self, team_id: str) -> list[Player]: ...

    def player(self, player_id: str) -> Player | None: ...

    def player_performances(self, player_id: str) -> list[PlayerPerformance]: ...

    def search(self, query: str) -> SearchResults: ...

    def news(self) -> list[NewsItem]: ...

    def parse_webhook(self, headers: Mapping[str, str], body: bytes) -> list[Snapshot]:
        """Turn a verified webhook body into snapshots, or raise NotSupported."""
        ...
