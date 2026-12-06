"""Production adapter for API-Sports (https://api-sports.io).

One account key covers the separate Football, American Football, Basketball
and Hockey APIs. The key is sent only from this server.

Coverage gaps with this provider (see docs/PROVIDERS.md):
* Tennis and cricket are not offered by API-Sports: those sports report
  "unavailable" in /v1/meta and the app hides them unless another adapter is
  configured.
* CFL availability must be confirmed on the account's /leagues listing.
* No licensed text commentary, audio or highlights: the app shows the factual
  event timeline ("Derived from official match events") instead.
* No webhooks: live data is polled, sharing one "live" request per sport per
  poll across all users.

Parsing follows the response shapes in API-Sports' public documentation and
is covered by tests with sample payloads; verify against a live key before
launch (listed in docs/VERIFICATION.md).
"""

from __future__ import annotations

import json
import threading
from dataclasses import replace
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Mapping

from ..domain.match_state import Snapshot, fingerprint
from ..domain.models import (
    CommentaryEntry,
    Competition,
    EventType,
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
from ..domain.timeutil import UTC, from_epoch, parse_iso, utc_now
from .base import (
    NotSupported,
    PlayerPerformance,
    ProviderError,
    RateLimited,
    SearchResults,
    SportCapabilities,
)

BASE_URLS = {
    Sport.FOOTBALL: "https://v3.football.api-sports.io",
    Sport.AMERICAN_FOOTBALL: "https://v1.american-football.api-sports.io",
    Sport.BASKETBALL: "https://v1.basketball.api-sports.io",
    Sport.ICE_HOCKEY: "https://v1.hockey.api-sports.io",
}
PREFIX = {
    Sport.FOOTBALL: "as-fb",
    Sport.AMERICAN_FOOTBALL: "as-af",
    Sport.BASKETBALL: "as-bb",
    Sport.ICE_HOCKEY: "as-ih",
}
SPORT_BY_PREFIX = {v: k for k, v in PREFIX.items()}

LIVE_CODES = {"1H", "2H", "ET", "P", "LIVE", "Q1", "Q2", "Q3", "Q4", "OT", "P1", "P2", "P3", "PT"}
BREAK_CODES = {"HT", "BT"}
FINISHED_CODES = {"FT", "AET", "PEN", "AWD", "WO", "AOT", "AP", "AW"}
POSTPONED_CODES = {"PST", "POST"}
CANCELLED_CODES = {"CANC", "ABD"}
SUSPENDED_CODES = {"SUSP", "INT", "INTR"}

FOOTBALL_STATS = {
    "Ball Possession": ("possession", "Possession", "%"),
    "Total Shots": ("shots", "Shots", None),
    "Shots on Goal": ("shots_on_target", "Shots on target", None),
    "Corner Kicks": ("corners", "Corners", None),
    "Fouls": ("fouls", "Fouls", None),
    "Offsides": ("offsides", "Offsides", None),
    "Yellow Cards": ("yellow_cards", "Yellow cards", None),
    "Red Cards": ("red_cards", "Red cards", None),
    "Goalkeeper Saves": ("saves", "Saves", None),
    "Passes %": ("pass_accuracy", "Pass accuracy", "%"),
    "expected_goals": ("expected_goals", "Expected goals (xG)", None),
}

HttpGet = Callable[[str, Mapping[str, Any], Mapping[str, str]], tuple[int, Mapping[str, str], Any]]


def _requests_get(url: str, params: Mapping[str, Any], headers: Mapping[str, str]):
    import requests

    try:
        resp = requests.get(url, params=params, headers=headers, timeout=10)
    except requests.RequestException as exc:
        raise ProviderError(f"network error: {exc}") from exc
    try:
        body = resp.json()
    except ValueError:
        body = None
    return resp.status_code, resp.headers, body


def map_status(code: str | None) -> MatchStatus:
    code = (code or "").upper()
    if code in LIVE_CODES:
        return MatchStatus.LIVE
    if code in BREAK_CODES:
        return MatchStatus.BREAK
    if code in FINISHED_CODES:
        return MatchStatus.FINISHED
    if code in POSTPONED_CODES:
        return MatchStatus.POSTPONED
    if code in CANCELLED_CODES:
        return MatchStatus.CANCELLED
    if code in SUSPENDED_CODES:
        return MatchStatus.SUSPENDED
    return MatchStatus.SCHEDULED


def resolve_season(rule: str | int, today: datetime) -> str | int:
    """Seasons in API-Sports are keyed by start year (or "YYYY-YYYY" for basketball)."""
    if isinstance(rule, int) or (isinstance(rule, str) and rule.isdigit()):
        return int(rule)
    y, m = today.year, today.month
    if rule == "auto-eu":  # Aug–May leagues
        return y if m >= 7 else y - 1
    if rule == "auto-nfl":  # Sep–Feb
        return y if m >= 3 else y - 1
    if rule == "auto-split":  # basketball "2026-2027"
        start = y if m >= 8 else y - 1
        return f"{start}-{start + 1}"
    if rule == "calendar":
        return y
    if isinstance(rule, str) and "-" in rule:
        return rule
    raise ValueError(f"Unknown season rule {rule!r}")


def _num(value: Any) -> float | int | None:
    """API-Sports statistics come as ints, floats, "54%", "1.23" or null."""
    if value is None or value == "":
        return None
    if isinstance(value, (int, float)):
        return value
    text = str(value).strip().rstrip("%")
    try:
        f = float(text)
    except ValueError:
        return None
    return int(f) if f.is_integer() and "." not in text else f


class ApiSportsProvider:
    name = "api_sports"
    is_demo = False

    def __init__(self, api_key: str, coverage_file: Path, http_get: HttpGet | None = None,
                 clock: Callable[[], datetime] = utc_now,
                 on_quota: Callable[[int | None], None] | None = None):
        self._key = api_key
        self._http = http_get or _requests_get
        self._clock = clock
        self._on_quota = on_quota
        coverage = json.loads(Path(coverage_file).read_text(encoding="utf-8"))
        self._coverage = [c for c in coverage["competitions"] if c.get("enabled", True)]
        self._last_scores: dict[str, tuple] = {}
        self._lock = threading.Lock()

    # ---- HTTP --------------------------------------------------------------

    def _get(self, sport: Sport, path: str, **params: Any) -> list:
        if sport not in BASE_URLS:
            raise NotSupported(f"API-Sports does not cover {sport.value}")
        status, headers, body = self._http(f"{BASE_URLS[sport]}/{path}", params,
                                           {"x-apisports-key": self._key})
        remaining = headers.get("x-ratelimit-requests-remaining") if headers else None
        if self._on_quota and remaining is not None and str(remaining).isdigit():
            self._on_quota(int(remaining))
        if status == 429:
            retry = headers.get("Retry-After") if headers else None
            raise RateLimited("API-Sports returned 429", float(retry) if retry and retry.isdigit() else 60)
        if status >= 400 or body is None:
            raise ProviderError(f"API-Sports HTTP {status}")
        errors = body.get("errors")
        if errors:  # API-Sports reports most errors with HTTP 200
            text = json.dumps(errors)
            if "rateLimit" in text or "request limit" in text.lower() or "requests" in errors:
                raise RateLimited(f"API-Sports quota: {text}", 60)
            raise ProviderError(f"API-Sports error: {text}")
        return body.get("response") or []

    # ---- ids ---------------------------------------------------------------

    @staticmethod
    def _split(entity_id: str) -> tuple[Sport, str]:
        parts = entity_id.split("-")
        if len(parts) < 3 or f"{parts[0]}-{parts[1]}" not in SPORT_BY_PREFIX:
            raise ProviderError(f"Not an API-Sports id: {entity_id}")
        return SPORT_BY_PREFIX[f"{parts[0]}-{parts[1]}"], parts[-1]

    def _comp_cfg(self, competition_id: str) -> dict:
        for c in self._coverage:
            if c["id"] == competition_id:
                return c
        raise ProviderError(f"Competition {competition_id} is not enabled in coverage.json")

    def _season(self, cfg: dict):
        return resolve_season(cfg.get("season", "auto-eu"), self._clock())

    # ---- capabilities --------------------------------------------------------

    def capabilities(self) -> list[SportCapabilities]:
        caps = []
        for sport in Sport:
            comps = tuple(c["id"] for c in self._coverage if c["sport"] == sport.value)
            if sport not in BASE_URLS:
                caps.append(SportCapabilities(sport, {}, (), "Not offered by API-Sports. "
                                              "Add a provider such as Sportradar to enable."))
                continue
            f = {"fixtures": "available", "live_scores": "available", "standings": "available",
                 "squads": "available", "commentary": "unavailable", "highlights": "unavailable",
                 "news": "partial", "webhooks": "unavailable"}
            if sport == Sport.FOOTBALL:
                f.update(events="available", lineups="available", statistics="available",
                         leaders="available", player_stats="available")
            elif sport == Sport.AMERICAN_FOOTBALL:
                f.update(events="available", lineups="unavailable", statistics="partial",
                         leaders="unavailable", player_stats="partial")
            elif sport == Sport.ICE_HOCKEY:
                f.update(events="available", lineups="unavailable", statistics="unavailable",
                         leaders="unavailable", player_stats="unavailable")
            else:
                f.update(events="unavailable", lineups="unavailable", statistics="partial",
                         leaders="unavailable", player_stats="partial")
            caps.append(SportCapabilities(sport, f, comps, "Polling only; no commentary feed."))
        return caps

    def competitions(self) -> list[Competition]:
        return [Competition(c["id"], Sport(c["sport"]), c["name"], c.get("country"), c.get("kind", "league"),
                            str(self._season(c))) for c in self._coverage]

    def _enabled_league_ids(self, sport: Sport) -> set[int]:
        return {int(c["provider_id"]) for c in self._coverage if c["sport"] == sport.value}

    # ---- fixtures ------------------------------------------------------------

    def fixtures(self, start_utc, end_utc, sports=None) -> list[Match]:
        out: list[Match] = []
        day = start_utc.astimezone(UTC).date()
        last = (end_utc - timedelta(seconds=1)).astimezone(UTC).date()
        for sport in BASE_URLS:
            if sports and sport not in sports:
                continue
            if not self._enabled_league_ids(sport):
                continue
            d = day
            while d <= last:
                out.extend(self._fixtures_on(sport, d.isoformat()))
                d += timedelta(days=1)
        return [m for m in out if start_utc <= m.start_time_utc < end_utc]

    def _fixtures_on(self, sport: Sport, date_iso: str) -> list[Match]:
        allowed = self._enabled_league_ids(sport)
        path = "fixtures" if sport == Sport.FOOTBALL else "games"
        rows = self._get(sport, path, date=date_iso, timezone="UTC")
        matches = [self._parse_any(sport, r) for r in rows]
        return [m for m in matches if m is not None and int(m.competition_id.split("-")[-1]) in allowed]

    def competition_matches(self, competition_id, start_utc, end_utc) -> list[Match]:
        cfg = self._comp_cfg(competition_id)
        sport = Sport(cfg["sport"])
        if sport == Sport.FOOTBALL:
            rows = self._get(sport, "fixtures", league=cfg["provider_id"], season=self._season(cfg),
                             timezone="UTC", **{"from": start_utc.date().isoformat(),
                                                "to": end_utc.date().isoformat()})
        else:
            rows = self._get(sport, "games", league=cfg["provider_id"], season=self._season(cfg),
                             timezone="UTC")
        matches = [m for m in (self._parse_any(sport, r) for r in rows) if m is not None]
        return [m for m in matches if start_utc <= m.start_time_utc < end_utc]

    def team_matches(self, team_id, start_utc, end_utc) -> list[Match]:
        sport, raw = self._split(team_id)
        if sport == Sport.FOOTBALL:
            rows = self._get(sport, "fixtures", team=raw, timezone="UTC",
                             **{"from": start_utc.date().isoformat(), "to": end_utc.date().isoformat()})
        else:
            cfgs = [c for c in self._coverage if c["sport"] == sport.value]
            season = self._season(cfgs[0]) if cfgs else self._clock().year
            rows = self._get(sport, "games", team=raw, season=season, timezone="UTC")
        matches = [m for m in (self._parse_any(sport, r) for r in rows) if m is not None]
        return [m for m in matches if start_utc <= m.start_time_utc < end_utc]

    def live_snapshots(self) -> list[Snapshot]:
        snaps: list[Snapshot] = []
        if self._enabled_league_ids(Sport.FOOTBALL):
            allowed = "-".join(str(i) for i in sorted(self._enabled_league_ids(Sport.FOOTBALL)))
            for row in self._get(Sport.FOOTBALL, "fixtures", live=allowed, timezone="UTC"):
                snaps.append(self._football_snapshot(row, include_events=True))
        today = self._clock().date().isoformat()
        for sport in (Sport.AMERICAN_FOOTBALL, Sport.BASKETBALL, Sport.ICE_HOCKEY):
            if not self._enabled_league_ids(sport):
                continue
            for match in self._fixtures_on(sport, today):
                if not match.status.is_active:
                    continue
                key = (match.score.home, match.score.away, match.status)
                with self._lock:
                    changed = self._last_scores.get(match.id) != key
                    self._last_scores[match.id] = key
                if changed and sport in (Sport.AMERICAN_FOOTBALL, Sport.ICE_HOCKEY):
                    # Spend an events call only when the score or status moved.
                    snaps.append(Snapshot(match, self._events_for(sport, match), complete=True))
                else:
                    snaps.append(Snapshot(match, [], complete=False))
        return snaps

    def match_snapshot(self, match_id: str) -> Snapshot:
        sport, raw = self._split(match_id)
        if sport == Sport.FOOTBALL:
            rows = self._get(sport, "fixtures", id=raw, timezone="UTC")
            if not rows:
                raise ProviderError(f"Fixture {raw} not found")
            return self._football_snapshot(rows[0], include_events=True)
        rows = self._get(sport, "games", id=raw, timezone="UTC")
        if not rows:
            raise ProviderError(f"Game {raw} not found")
        match = self._parse_any(sport, rows[0])
        if match is None:
            raise ProviderError(f"Game {raw} could not be parsed")
        if sport in (Sport.AMERICAN_FOOTBALL, Sport.ICE_HOCKEY):
            return Snapshot(match, self._events_for(sport, match), complete=True)
        return Snapshot(match, [], complete=False)

    def match_detail(self, match_id: str) -> MatchDetail:
        sport, raw = self._split(match_id)
        if sport != Sport.FOOTBALL:
            snap = self.match_snapshot(match_id)
            stats = self._game_stats(sport, raw) if sport == Sport.AMERICAN_FOOTBALL else None
            return MatchDetail(snap.match, snap.events, stats, None, [])
        rows = self._get(sport, "fixtures", id=raw, timezone="UTC")
        if not rows:
            raise ProviderError(f"Fixture {raw} not found")
        row = rows[0]
        snap = self._football_snapshot(row, include_events=True)
        home_id = (row.get("teams") or {}).get("home", {}).get("id")
        return MatchDetail(snap.match, snap.events, self._football_stats(row, home_id),
                           self._football_lineups(row, home_id), [])

    def commentary(self, match_id: str) -> list[CommentaryEntry] | None:
        return None  # no licensed commentary feed from this provider

    # ---- football parsing ------------------------------------------------------

    def _parse_any(self, sport: Sport, row: dict) -> Match | None:
        try:
            if sport == Sport.FOOTBALL:
                return self._football_match(row)
            if sport == Sport.AMERICAN_FOOTBALL:
                return self._gridiron_match(row)
            if sport == Sport.BASKETBALL:
                return self._basketball_match(row)
            return self._hockey_match(row)
        except (KeyError, TypeError, ValueError):
            return None  # one malformed row must not hide the whole day

    def _football_match(self, row: dict) -> Match:
        fx, league, teams = row["fixture"], row["league"], row["teams"]
        goals, score = row.get("goals") or {}, row.get("score") or {}
        status = fx.get("status") or {}
        code = status.get("short")
        mstatus = map_status(code)
        elapsed, extra = status.get("elapsed"), status.get("extra")
        if mstatus == MatchStatus.FINISHED:
            clock = code if code in ("AET", "PEN") else "FT"
        elif code == "HT":
            clock = "HT"
        elif elapsed is not None:
            clock = f"{elapsed}+{extra}'" if extra else f"{elapsed}'"
        else:
            clock = None
        periods = []
        ht, ft = score.get("halftime") or {}, score.get("fulltime") or {}
        if ht.get("home") is not None:
            periods.append(PeriodScore("1st half", ht.get("home"), ht.get("away")))
            if ft.get("home") is not None:
                periods.append(PeriodScore("2nd half", ft["home"] - ht["home"], ft["away"] - ht["away"]))
        et, pen = score.get("extratime") or {}, score.get("penalty") or {}
        if et.get("home") is not None:
            periods.append(PeriodScore("Extra time", et.get("home"), et.get("away")))
        if pen.get("home") is not None:
            periods.append(PeriodScore("Penalties", pen.get("home"), pen.get("away")))
        start = from_epoch(fx["timestamp"]) if fx.get("timestamp") else parse_iso(fx["date"])
        detail = status.get("long") if mstatus in (MatchStatus.POSTPONED, MatchStatus.CANCELLED,
                                                   MatchStatus.SUSPENDED) else None
        return Match(
            id=f"as-fb-{fx['id']}", sport=Sport.FOOTBALL, competition_id=f"as-fb-{league['id']}",
            home_team_id=f"as-fb-t-{teams['home']['id']}", away_team_id=f"as-fb-t-{teams['away']['id']}",
            start_time_utc=start, status=mstatus, score=Score(goals.get("home"), goals.get("away")),
            period_scores=periods, clock=clock, period_label=status.get("long"), status_detail=detail,
            venue=(fx.get("venue") or {}).get("name"), round=league.get("round"),
            has_lineups=True, has_statistics=True,
            home_name=teams["home"].get("name"), away_name=teams["away"].get("name"),
            competition_name=league.get("name"),
        )

    def _football_snapshot(self, row: dict, include_events: bool) -> Snapshot:
        match = self._football_match(row)
        if not include_events or "events" not in row:
            return Snapshot(match, [], complete=False)
        home_id = row["teams"]["home"]["id"]
        return Snapshot(match, self._football_events(match.id, row.get("events") or [], home_id), complete=True)

    @staticmethod
    def _football_events(match_id: str, raw: list[dict], home_id: int) -> list[MatchEvent]:
        events: list[MatchEvent] = []
        var_cancellations: list[tuple[int, Side, str]] = []
        for e in raw:
            t = e.get("time") or {}
            elapsed, extra = t.get("elapsed") or 0, t.get("extra") or 0
            clock = f"{elapsed}+{extra}'" if extra else f"{elapsed}'"
            side = Side.HOME if (e.get("team") or {}).get("id") == home_id else Side.AWAY
            etype_raw, detail = (e.get("type") or "").lower(), e.get("detail") or ""
            player = (e.get("player") or {}).get("name")
            assist = (e.get("assist") or {}).get("name")
            sort = (elapsed + extra) * 60
            etype: EventType | None
            if etype_raw == "goal":
                etype = {"Own Goal": EventType.OWN_GOAL, "Penalty": EventType.PENALTY_GOAL,
                         "Missed Penalty": None}.get(detail, EventType.GOAL)
            elif etype_raw == "card":
                etype = EventType.YELLOW_CARD if detail == "Yellow Card" else EventType.RED_CARD
            elif etype_raw == "subst":
                etype = EventType.SUBSTITUTION
                detail = f"{player or 'Unknown'} / {assist or 'Unknown'}"
                assist = None
            elif etype_raw == "var":
                etype = EventType.VAR_DECISION
                lowered = detail.lower()
                if "goal cancelled" in lowered or "goal disallowed" in lowered:
                    var_cancellations.append((sort, side, detail))
            else:
                etype = None
            if etype is None:
                continue
            ev = MatchEvent(id="", match_id=match_id, type=etype, side=side, period=None, clock=clock,
                            sort_key=sort, player_id=None, player_name=player, assist_player_name=assist,
                            detail=detail or None)
            events.append(replace(ev, id=fingerprint(ev)))
        # Feeds that keep a VAR-cancelled goal in the list: mark it retracted.
        for when, side, detail in var_cancellations:
            candidates = [i for i, ev in enumerate(events)
                          if ev.type in (EventType.GOAL, EventType.PENALTY_GOAL, EventType.OWN_GOAL)
                          and ev.side == side and 0 <= when - ev.sort_key <= 600 and not ev.retracted]
            if candidates:
                i = max(candidates, key=lambda k: events[k].sort_key)
                events[i] = replace(events[i], retracted=True, retraction_reason=f"VAR: {detail}")
        return events

    @staticmethod
    def _football_stats(row: dict, home_id: int | None) -> list[StatLine] | None:
        blocks = row.get("statistics") or []
        if len(blocks) < 2:
            return None
        by_side: dict[Side, dict[str, Any]] = {}
        for block in blocks:
            side = Side.HOME if (block.get("team") or {}).get("id") == home_id else Side.AWAY
            by_side[side] = {s.get("type"): s.get("value") for s in block.get("statistics") or []}
        lines = []
        for raw_type, (key, label, unit) in FOOTBALL_STATS.items():
            if raw_type not in by_side.get(Side.HOME, {}) and raw_type not in by_side.get(Side.AWAY, {}):
                continue
            lines.append(StatLine(key, label, _num(by_side.get(Side.HOME, {}).get(raw_type)),
                                  _num(by_side.get(Side.AWAY, {}).get(raw_type)), unit))
        return lines

    @staticmethod
    def _football_lineups(row: dict, home_id: int | None) -> list[Lineup] | None:
        raw = row.get("lineups") or []
        if not raw:
            return None
        lineups = []
        for block in raw:
            side = Side.HOME if (block.get("team") or {}).get("id") == home_id else Side.AWAY

            def players(key: str) -> tuple[LineupPlayer, ...]:
                out = []
                for item in block.get(key) or []:
                    p = item.get("player") or {}
                    out.append(LineupPlayer(f"as-fb-p-{p['id']}" if p.get("id") else None,
                                            p.get("name") or "Unknown", p.get("number"), p.get("pos")))
                return tuple(out)

            lineups.append(Lineup(side, block.get("formation"), players("startXI"), players("substitutes"),
                                  (block.get("coach") or {}).get("name"), confirmed=True))
        return lineups

    # ---- other sports parsing --------------------------------------------------

    @staticmethod
    def _quarters(scores: dict, keys: list[tuple[str, str]]) -> list[PeriodScore]:
        home, away = scores.get("home") or {}, scores.get("away") or {}
        out = []
        for key, label in keys:
            h, a = home.get(key), away.get(key)
            if h is None and a is None:
                continue
            out.append(PeriodScore(label, h, a))
        return out

    def _gridiron_match(self, row: dict) -> Match:
        game, league, teams, scores = row["game"], row["league"], row["teams"], row.get("scores") or {}
        status = game.get("status") or {}
        date = game.get("date") or {}
        start = from_epoch(date["timestamp"]) if date.get("timestamp") else parse_iso(
            f"{date['date']}T{date.get('time', '00:00')}:00+00:00")
        keys = [("quarter_1", "Q1"), ("quarter_2", "Q2"), ("quarter_3", "Q3"), ("quarter_4", "Q4"),
                ("overtime", "OT")]
        mstatus = map_status(status.get("short"))
        return Match(
            id=f"as-af-{game['id']}", sport=Sport.AMERICAN_FOOTBALL, competition_id=f"as-af-{league['id']}",
            home_team_id=f"as-af-t-{teams['home']['id']}", away_team_id=f"as-af-t-{teams['away']['id']}",
            start_time_utc=start, status=mstatus,
            score=Score((scores.get("home") or {}).get("total"), (scores.get("away") or {}).get("total")),
            period_scores=self._quarters(scores, keys), clock=status.get("timer"),
            period_label=status.get("long"), venue=(game.get("venue") or {}).get("name"),
            round=game.get("week"), has_statistics=True,
            status_detail=status.get("long") if not (mstatus.is_active or mstatus in (
                MatchStatus.SCHEDULED, MatchStatus.FINISHED)) else None,
            home_name=teams["home"].get("name"), away_name=teams["away"].get("name"),
            competition_name=league.get("name"),
        )

    def _basketball_match(self, row: dict) -> Match:
        league, teams, scores, status = row["league"], row["teams"], row.get("scores") or {}, row.get("status") or {}
        start = from_epoch(row["timestamp"]) if row.get("timestamp") else parse_iso(row["date"])
        keys = [("quarter_1", "Q1"), ("quarter_2", "Q2"), ("quarter_3", "Q3"), ("quarter_4", "Q4"),
                ("over_time", "OT")]
        mstatus = map_status(status.get("short"))
        return Match(
            id=f"as-bb-{row['id']}", sport=Sport.BASKETBALL, competition_id=f"as-bb-{league['id']}",
            home_team_id=f"as-bb-t-{teams['home']['id']}", away_team_id=f"as-bb-t-{teams['away']['id']}",
            start_time_utc=start, status=mstatus,
            score=Score((scores.get("home") or {}).get("total"), (scores.get("away") or {}).get("total")),
            period_scores=self._quarters(scores, keys),
            clock=status.get("timer"), period_label=status.get("long"),
            home_name=teams["home"].get("name"), away_name=teams["away"].get("name"),
            competition_name=league.get("name"),
        )

    def _hockey_match(self, row: dict) -> Match:
        league, teams, scores, status = row["league"], row["teams"], row.get("scores") or {}, row.get("status") or {}
        start = from_epoch(row["timestamp"]) if row.get("timestamp") else parse_iso(row["date"])
        periods = []
        for key, label in (("first", "P1"), ("second", "P2"), ("third", "P3"), ("overtime", "OT"),
                           ("penalties", "SO")):
            value = (row.get("periods") or {}).get(key)
            if value and "-" in str(value):
                h, a = (_num(x) for x in str(value).split("-", 1))
                periods.append(PeriodScore(label, int(h) if h is not None else None,
                                           int(a) if a is not None else None))
        mstatus = map_status(status.get("short"))
        return Match(
            id=f"as-ih-{row['id']}", sport=Sport.ICE_HOCKEY, competition_id=f"as-ih-{league['id']}",
            home_team_id=f"as-ih-t-{teams['home']['id']}", away_team_id=f"as-ih-t-{teams['away']['id']}",
            start_time_utc=start, status=mstatus, score=Score(scores.get("home"), scores.get("away")),
            period_scores=periods, clock=row.get("timer"), period_label=status.get("long"),
            home_name=teams["home"].get("name"), away_name=teams["away"].get("name"),
            competition_name=league.get("name"),
        )

    def _events_for(self, sport: Sport, match: Match) -> list[MatchEvent]:
        raw_id = match.id.split("-")[-1]
        home_raw = match.home_team_id.split("-")[-1]
        events: list[MatchEvent] = []
        if sport == Sport.AMERICAN_FOOTBALL:
            rows = self._get(sport, "games/events", id=raw_id)
            types = {"TD": (EventType.TOUCHDOWN, 6), "FG": (EventType.FIELD_GOAL, 3),
                     "PAT": (EventType.EXTRA_POINT, 1), "2PT": (EventType.TWO_POINT, 2),
                     "SF": (EventType.SAFETY, 2)}
            for i, r in enumerate(rows):
                etype, pts = types.get((r.get("type") or "").upper(), (None, None))
                if etype is None:
                    continue
                quarter = str(r.get("quarter") or "")
                q = "".join(ch for ch in quarter if ch.isdigit())[:1] or "0"
                side = Side.HOME if str((r.get("team") or {}).get("id")) == home_raw else Side.AWAY
                ev = MatchEvent("", match.id, etype, side, f"Q{q}", f"Q{q} {r.get('minute') or ''}".strip(),
                                int(q) * 10000 + i, None, (r.get("player") or {}).get("name"),
                                None, r.get("comment"), pts)
                events.append(replace(ev, id=fingerprint(ev)))
        elif sport == Sport.ICE_HOCKEY:
            rows = self._get(sport, "games/events", game=raw_id)
            for i, r in enumerate(rows):
                if (r.get("type") or "").lower() != "goal":
                    continue
                period = str(r.get("period") or "")
                side = Side.HOME if str((r.get("team") or {}).get("id")) == home_raw else Side.AWAY
                players, assists = r.get("players") or [], r.get("assists") or []
                pnum = "".join(ch for ch in period if ch.isdigit()) or "4"
                minute = _num(r.get("minute")) or 0
                ev = MatchEvent("", match.id, EventType.GOAL, side, period, f"{period} {r.get('minute') or ''}".strip(),
                                (int(pnum) - 1) * 1200 + int(minute) * 60 + i, None,
                                players[0] if players else None, assists[0] if assists else None,
                                r.get("comment"))
                events.append(replace(ev, id=fingerprint(ev)))
        return events

    def _game_stats(self, sport: Sport, raw_id: str) -> list[StatLine] | None:
        try:
            rows = self._get(sport, "games/statistics/teams", id=raw_id)
        except ProviderError:
            return None
        if len(rows) < 2:
            return None

        def stat(row: dict, *path: str):
            node: Any = row.get("statistics") or {}
            for key in path:
                node = node.get(key) if isinstance(node, dict) else None
            return _num(node)

        h, a = rows[0], rows[1]
        return [
            StatLine("total_yards", "Total yards", stat(h, "yards", "total"), stat(a, "yards", "total")),
            StatLine("passing_yards", "Passing yards", stat(h, "passing", "total"), stat(a, "passing", "total")),
            StatLine("rushing_yards", "Rushing yards", stat(h, "rushings", "total"), stat(a, "rushings", "total")),
            StatLine("turnovers", "Turnovers", stat(h, "turnovers", "total"), stat(a, "turnovers", "total")),
        ]

    # ---- reference data ----------------------------------------------------------

    def standings(self, competition_id: str) -> Standings | None:
        cfg = self._comp_cfg(competition_id)
        sport = Sport(cfg["sport"])
        if cfg.get("kind") == "cup" and not cfg.get("has_table"):
            return None
        rows_out: list[StandingRow] = []
        prefix = PREFIX[sport]
        if sport == Sport.FOOTBALL:
            resp = self._get(sport, "standings", league=cfg["provider_id"], season=self._season(cfg))
            groups = ((resp[0].get("league") or {}).get("standings") if resp else None) or []
            for group in groups:
                for r in group:
                    al = r.get("all") or {}
                    g = al.get("goals") or {}
                    rows_out.append(StandingRow(
                        r.get("rank"), f"{prefix}-t-{r['team']['id']}", r["team"].get("name"),
                        al.get("played"), al.get("win"), al.get("draw"), al.get("lose"),
                        g.get("for"), g.get("against"), r.get("points"), r.get("form"),
                        r.get("group") if len(groups) > 1 else None))
        else:
            resp = self._get(sport, "standings", league=cfg["provider_id"], season=self._season(cfg))
            flat = [r for block in resp for r in (block if isinstance(block, list) else [block])]
            for r in flat:
                games = r.get("games") or {}
                win = games.get("win") or {}
                lose = games.get("lose") or {}
                pts = r.get("points")
                rows_out.append(StandingRow(
                    r.get("position"), f"{prefix}-t-{(r.get('team') or {}).get('id')}",
                    (r.get("team") or {}).get("name") or "Unavailable", games.get("played"),
                    win.get("total") if isinstance(win, dict) else r.get("won"),
                    None, lose.get("total") if isinstance(lose, dict) else r.get("lost"),
                    pts.get("for") if isinstance(pts, dict) else None,
                    pts.get("against") if isinstance(pts, dict) else None,
                    pts if isinstance(pts, int) else None, r.get("form"), r.get("group", {}).get("name")
                    if isinstance(r.get("group"), dict) else None))
        return Standings(competition_id, tuple(rows_out), self._clock())

    def leaders(self, competition_id: str) -> list[Leaders]:
        cfg = self._comp_cfg(competition_id)
        if cfg["sport"] != Sport.FOOTBALL.value:
            return []
        out = []
        for path, key, label in (("players/topscorers", "goals", "Top scorers"),
                                 ("players/topassists", "assists", "Assists")):
            rows = self._get(Sport.FOOTBALL, path, league=cfg["provider_id"], season=self._season(cfg))
            entries = []
            for i, r in enumerate(rows[:10]):
                p = r.get("player") or {}
                st = (r.get("statistics") or [{}])[0]
                team = st.get("team") or {}
                goals = st.get("goals") or {}
                value = goals.get("total") if key == "goals" else goals.get("assists")
                entries.append(LeaderEntry(i + 1, f"as-fb-p-{p.get('id')}", p.get("name") or "Unknown",
                                           f"as-fb-t-{team.get('id')}", team.get("name"), value))
            out.append(Leaders(competition_id, key, label, tuple(entries)))
        return out

    def team(self, team_id: str) -> Team | None:
        sport, raw = self._split(team_id)
        rows = self._get(sport, "teams", id=raw)
        if not rows:
            return None
        t = rows[0].get("team", rows[0])
        comps = tuple(c["id"] for c in self._coverage if c["sport"] == sport.value)
        return Team(team_id, sport, t.get("name"), t.get("code") or (t.get("name") or "")[:3].upper(),
                    (t.get("country") if isinstance(t.get("country"), str) else (t.get("country") or {}).get("name")),
                    comps)

    def squad(self, team_id: str) -> list[Player]:
        sport, raw = self._split(team_id)
        if sport != Sport.FOOTBALL:
            rows = self._get(sport, "players", team=raw,
                             season=self._season(next(c for c in self._coverage if c["sport"] == sport.value)))
            return [Player(f"{PREFIX[sport]}-p-{p.get('id')}", sport, p.get("name") or "Unknown", team_id,
                           p.get("position"), None,
                           int(n) if (n := _num(p.get("number"))) is not None else None) for p in rows]
        rows = self._get(sport, "players/squads", team=raw)
        players = (rows[0].get("players") if rows else None) or []
        return [Player(f"as-fb-p-{p.get('id')}", sport, p.get("name") or "Unknown", team_id, p.get("position"),
                       None, p.get("number")) for p in players]

    def player(self, player_id: str) -> Player | None:
        sport, raw = self._split(player_id)
        if sport != Sport.FOOTBALL:
            raise NotSupported("Player profiles are only available for football with API-Sports")
        season = resolve_season("auto-eu", self._clock())
        rows = self._get(sport, "players", id=raw, season=season)
        if not rows:
            return None
        p, stats = rows[0].get("player") or {}, rows[0].get("statistics") or []
        totals: dict[str, float | int | None] = {"appearances": None, "goals": None, "assists": None,
                                                 "minutes": None, "yellow_cards": None}
        team_id = None
        for s in stats:
            team_id = team_id or f"as-fb-t-{(s.get('team') or {}).get('id')}"
            games, goals, cards = s.get("games") or {}, s.get("goals") or {}, s.get("cards") or {}
            for key, value in (("appearances", games.get("appearences")), ("minutes", games.get("minutes")),
                               ("goals", goals.get("total")), ("assists", goals.get("assists")),
                               ("yellow_cards", cards.get("yellow"))):
                if value is not None:
                    totals[key] = (totals[key] or 0) + value
        birth = (p.get("birth") or {}).get("date")
        return Player(player_id, sport, p.get("name") or "Unknown", team_id,
                      (stats[0].get("games") or {}).get("position") if stats else None, p.get("nationality"),
                      None, int(birth[:4]) if birth else None, totals)

    def player_performances(self, player_id: str) -> list[PlayerPerformance]:
        # Per-match player lines need one call per fixture; not worth the quota.
        return []

    def search(self, query: str) -> SearchResults:
        q = query.strip()
        if len(q) < 3:  # API-Sports rejects shorter search strings
            return SearchResults()
        results = SearchResults()
        ql = q.lower()
        results.competitions = [c for c in self.competitions() if ql in c.name.lower()]
        for sport in BASE_URLS:
            if not self._enabled_league_ids(sport):
                continue
            for row in self._get(sport, "teams", search=q)[:10]:
                t = row.get("team", row)
                results.teams.append(Team(f"{PREFIX[sport]}-t-{t.get('id')}", sport, t.get("name"),
                                          t.get("code") or (t.get("name") or "")[:3].upper()))
        return results

    def news(self) -> list[NewsItem]:
        return []  # news comes from operator-configured RSS sources, see services/news.py

    def parse_webhook(self, headers, body) -> list[Snapshot]:
        raise NotSupported("API-Sports does not offer webhooks; live data is polled")
