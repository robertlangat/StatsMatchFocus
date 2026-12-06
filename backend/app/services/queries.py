"""Read models for the HTTP API. Returns plain JSON-ready dicts.

Kept free of FastAPI so it can be unit tested on its own.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from ..domain.commentary import derive_commentary, merge_commentary
from ..domain.models import Match, MatchStatus, Sport, json_safe
from ..domain.timeutil import UTC, local_day_window, to_iso_utc
from ..providers.base import NotSupported, SportCapabilities
from ..store.base import ALERT_KINDS, FOLLOW_KINDS, Device, Follow
from .gateway import TTL_PAST, TTL_REFERENCE, TTL_TODAY, TTL_UPCOMING, Fresh, Unavailable
from .notifications import MatchNames

SPORT_ORDER = [s for s in Sport]
LIFECYCLE = {MatchStatus.SCHEDULED: 0, MatchStatus.LIVE: 1, MatchStatus.BREAK: 1, MatchStatus.SUSPENDED: 1,
             MatchStatus.FINISHED: 2, MatchStatus.POSTPONED: 2, MatchStatus.CANCELLED: 2}

STATUS_TEXT = {
    MatchStatus.SCHEDULED: "Scheduled",
    MatchStatus.LIVE: "Live",
    MatchStatus.BREAK: "Break",
    MatchStatus.FINISHED: "Finished",
    MatchStatus.POSTPONED: "Postponed",
    MatchStatus.CANCELLED: "Cancelled",
    MatchStatus.SUSPENDED: "Suspended",
}


class BadRequest(ValueError):
    pass


class NotFound(LookupError):
    pass


def _combine(freshes: list[Fresh]) -> dict[str, Any]:
    if not freshes:
        return {"last_updated": None, "stale": False, "reason": None}
    times = [f.fetched_at for f in freshes if f.fetched_at]
    stale = [f for f in freshes if f.stale]
    return {
        "last_updated": to_iso_utc(min(times)) if times else None,
        "stale": bool(stale),
        "reason": stale[0].reason if stale else None,
    }


class Queries:
    def __init__(self, container):
        self.c = container

    # ---- helpers -------------------------------------------------------------

    @property
    def gw(self):
        return self.c.gateway

    @property
    def provider(self):
        return self.c.provider

    def _caps(self) -> dict[Sport, SportCapabilities]:
        return {c.sport: c for c in self.provider.capabilities()}

    def _competitions(self) -> dict[str, Any]:
        fresh = self.gw.get("competitions", 24 * 3600, self.provider.competitions)
        return {c.id: c for c in fresh.value}

    def names(self, match: Match) -> MatchNames:
        home = match.home_name or self._team_name(match.home_team_id)
        away = match.away_name or self._team_name(match.away_team_id)
        comp = match.competition_name
        if comp is None:
            c = self._competitions().get(match.competition_id)
            comp = c.name if c else "Competition"
        return MatchNames(home, away, comp)

    def _team_name(self, team_id: str) -> str:
        try:
            team = self.gw.get(f"team:{team_id}", TTL_REFERENCE, lambda: self.provider.team(team_id)).value
        except (Unavailable, NotSupported):
            team = None
        return team.name if team else "Unavailable"

    def summary(self, m: Match) -> dict[str, Any]:
        names = self.names(m)
        return {
            "id": m.id,
            "sport": m.sport.value,
            "competition_id": m.competition_id,
            "competition_name": names.competition,
            "status": m.status.value,
            "status_text": STATUS_TEXT[m.status],
            "status_detail": m.status_detail,
            "start_time": to_iso_utc(m.start_time_utc),
            "original_start_time": (to_iso_utc(m.original_start_time_utc)
                                    if m.original_start_time_utc and m.is_rescheduled else None),
            "clock": m.clock,
            "period_label": m.period_label,
            "situation": m.situation,
            "home": {"id": m.home_team_id, "name": names.home, "short": m.home_short},
            "away": {"id": m.away_team_id, "name": names.away, "short": m.away_short},
            "score": {"home": m.score.home, "away": m.score.away},
            "period_scores": json_safe(m.period_scores),
            "venue": m.venue,
            "round": m.round,
            "is_demo": m.is_demo,
        }

    def _prefer(self, fixture: Match, stored: Match | None) -> Match:
        """Pick the fresher of the fixtures-list copy and the poller's copy."""
        if stored is None:
            return fixture
        if fixture.provider_updated_at and stored.provider_updated_at:
            return stored if stored.provider_updated_at >= fixture.provider_updated_at else fixture
        return stored if LIFECYCLE[stored.status] >= LIFECYCLE[fixture.status] else fixture

    def _day_fixtures(self, d: date) -> Fresh[list[Match]]:
        start = datetime(d.year, d.month, d.day, tzinfo=UTC)
        today = datetime.now(UTC).date() if self.c.clock is None else self.c.clock().date()
        ttl = TTL_TODAY if d == today else TTL_PAST if d < today else TTL_UPCOMING
        return self.gw.get(f"fixtures:{d.isoformat()}", ttl,
                           lambda: self.provider.fixtures(start, start + timedelta(days=1)))

    # ---- endpoints -------------------------------------------------------------

    def meta(self) -> dict[str, Any]:
        s = self.c.settings
        return {
            "mode": s.app_mode,
            "provider": self.provider.name,
            "demo": self.provider.is_demo,
            "sports": [
                {"sport": cap.sport.value, "available": bool(cap.competitions),
                 "features": dict(cap.features), "competitions": list(cap.competitions), "notes": cap.notes}
                for cap in self.provider.capabilities()
            ],
            "alert_kinds": list(ALERT_KINDS),
            "server_time": to_iso_utc(self.c.clock()),
        }

    def scores(self, day: date, tz: str, live_only: bool = False, sports: set[Sport] | None = None,
               follow_teams: set[str] | None = None, follow_competitions: set[str] | None = None) -> dict:
        start, end = local_day_window(day, tz)
        follow_teams, follow_competitions = follow_teams or set(), follow_competitions or set()
        freshes, matches = [], {}
        d = start.date()
        while d <= (end - timedelta(seconds=1)).date():
            try:
                fresh = self._day_fixtures(d)
            except Unavailable as exc:
                return {"date": day.isoformat(), "tz": tz, "groups": [], "live_count": 0,
                        "freshness": {"last_updated": None, "stale": True, "reason": str(exc)},
                        "demo": self.provider.is_demo}
            freshes.append(fresh)
            for m in fresh.value:
                if start <= m.start_time_utc < end:
                    stored, _ = self.c.store.get_match_state(m.id)
                    matches[m.id] = self._prefer(m, stored)
            d += timedelta(days=1)
        selected = [m for m in matches.values()
                    if (not live_only or m.status.is_active) and (not sports or m.sport in sports)]
        groups: dict[str, list[Match]] = {}
        for m in selected:
            groups.setdefault(m.competition_id, []).append(m)

        def group_rank(cid: str) -> tuple:
            ms = groups[cid]
            has_team = any(m.home_team_id in follow_teams or m.away_team_id in follow_teams for m in ms)
            name = self.names(ms[0]).competition
            return (cid not in follow_competitions, not has_team, SPORT_ORDER.index(ms[0].sport), name)

        out = []
        for cid in sorted(groups, key=group_rank):
            ms = sorted(groups[cid], key=lambda m: (m.start_time_utc, m.id))
            out.append({
                "competition": {"id": cid, "name": self.names(ms[0]).competition, "sport": ms[0].sport.value},
                "followed": cid in follow_competitions,
                "matches": [self.summary(m) for m in ms],
            })
        freshness = _combine(freshes)
        live_count = sum(1 for m in matches.values() if m.status.is_active)
        if live_count and freshness["last_updated"] and not freshness["stale"]:
            oldest = min(f.fetched_at for f in freshes if f.fetched_at)
            if (self.c.clock() - oldest).total_seconds() > self.c.settings.stale_after_seconds:
                freshness.update(stale=True, reason="Live scores are older than expected")
        return {"date": day.isoformat(), "tz": tz, "groups": out, "live_count": live_count,
                "freshness": freshness, "demo": self.provider.is_demo}

    def match(self, match_id: str) -> dict[str, Any]:
        try:
            current = self.c.pipeline.current(match_id)
        except Unavailable as exc:
            raise NotFound(str(exc)) from exc
        match, events = current.value
        live = match.status.is_active
        detail_reason = None
        try:
            detail = self.gw.get(f"detail:{match_id}", 30 if live else 600,
                                 lambda: self.provider.match_detail(match_id))
            stats, lineups, highlights = detail.value.statistics, detail.value.lineups, detail.value.highlights
            freshes = [current, detail]
        except Unavailable as exc:
            stats, lineups, highlights, detail_reason = None, None, [], str(exc)
            freshes = [current]
        caps = self._caps().get(match.sport)
        standings = None
        if caps and caps.supports("standings"):
            standings = self._standings_payload(match.competition_id, highlight={match.home_team_id,
                                                                                 match.away_team_id})
        body = self.summary(match)
        body.update({
            "events": [json_safe(e) for e in events],
            "statistics": json_safe(stats) if stats is not None else None,
            "lineups": json_safe(lineups) if lineups is not None else None,
            "standings": standings,
            "highlights": json_safe(highlights),
            "audio": json_safe(match.audio) if match.audio else None,
            "commentary_available": bool(events) or match.has_commentary,
            "features": dict(caps.features) if caps else {},
            "detail_unavailable_reason": detail_reason,
            "freshness": _combine(freshes),
        })
        return body

    def commentary(self, match_id: str) -> dict[str, Any]:
        current = self.c.pipeline.current(match_id)
        match, events = current.value
        names = self.names(match)
        try:
            licensed = self.gw.get(f"commentary:{match_id}", 15 if match.status.is_active else 600,
                                   lambda: self.provider.commentary(match_id))
            licensed_entries = licensed.value
        except (Unavailable, NotSupported):
            licensed_entries = None
        entries, mode = merge_commentary(licensed_entries, derive_commentary(events, names.home, names.away))
        source = (entries[0].source if mode == "licensed" and entries else
                  "Derived from official match events")
        return {
            "match_id": match_id,
            "mode": mode,
            "source_label": source,
            "entries": [json_safe(e) for e in entries],
            "audio": json_safe(match.audio) if match.audio else None,
            "freshness": current.freshness(),
        }

    def _standings_payload(self, competition_id: str, highlight: set[str] | None = None,
                           live: bool = False) -> dict | None:
        try:
            fresh = self.gw.get(f"standings:{competition_id}", 60 if live else 300,
                                lambda: self.provider.standings(competition_id))
        except (Unavailable, NotSupported):
            return None
        if fresh.value is None:
            return None
        data = json_safe(fresh.value)
        data["highlight_team_ids"] = sorted(highlight or [])
        data["freshness"] = fresh.freshness()
        return data

    def competition(self, competition_id: str) -> dict[str, Any]:
        comp = self._competitions().get(competition_id)
        if comp is None:
            raise NotFound(f"Unknown competition {competition_id}")
        now = self.c.clock()
        try:
            fresh = self.gw.get(f"comp-matches:{competition_id}", 120,
                                lambda: self.provider.competition_matches(
                                    competition_id, now - timedelta(days=14), now + timedelta(days=14)))
            matches = fresh.value
        except Unavailable:
            fresh, matches = None, []
        live = any(m.status.is_active for m in matches)
        fixtures = sorted((m for m in matches if m.status in (MatchStatus.SCHEDULED, MatchStatus.POSTPONED)
                           or m.status.is_active), key=lambda m: m.start_time_utc)
        results = sorted((m for m in matches if m.status in (MatchStatus.FINISHED, MatchStatus.CANCELLED)),
                         key=lambda m: m.start_time_utc, reverse=True)
        try:
            leaders = self.gw.get(f"leaders:{competition_id}", 3600,
                                  lambda: self.provider.leaders(competition_id)).value
        except (Unavailable, NotSupported):
            leaders = []
        caps = self._caps().get(comp.sport)
        return {
            "competition": json_safe(comp),
            "fixtures": [self.summary(m) for m in fixtures],
            "results": [self.summary(m) for m in results],
            "standings": self._standings_payload(competition_id, live=live),
            "leaders": json_safe(leaders),
            "features": dict(caps.features) if caps else {},
            "freshness": fresh.freshness() if fresh else {"last_updated": None, "stale": True,
                                                          "reason": "Fixtures unavailable"},
        }

    def team(self, team_id: str) -> dict[str, Any]:
        try:
            team = self.gw.get(f"team:{team_id}", TTL_REFERENCE, lambda: self.provider.team(team_id)).value
        except Unavailable as exc:
            raise NotFound(str(exc)) from exc
        if team is None:
            raise NotFound(f"Unknown team {team_id}")
        now = self.c.clock()
        try:
            fresh = self.gw.get(f"team-matches:{team_id}", 300, lambda: self.provider.team_matches(
                team_id, now - timedelta(days=30), now + timedelta(days=30)))
            matches = fresh.value
        except Unavailable:
            fresh, matches = None, []
        upcoming = sorted((m for m in matches if m.status in (MatchStatus.SCHEDULED, MatchStatus.POSTPONED)
                           or m.status.is_active), key=lambda m: m.start_time_utc)[:6]
        recent = sorted((m for m in matches if m.status == MatchStatus.FINISHED),
                        key=lambda m: m.start_time_utc, reverse=True)[:6]
        try:
            squad = self.gw.get(f"squad:{team_id}", TTL_REFERENCE, lambda: self.provider.squad(team_id)).value
        except (Unavailable, NotSupported):
            squad = None
        primary = team.competition_ids[0] if team.competition_ids else (
            matches[0].competition_id if matches else None)
        news = [n for n in self._news() if team_id in n.team_ids or team.name.lower() in n.title.lower()]
        return {
            "team": json_safe(team),
            "upcoming": [self.summary(m) for m in upcoming],
            "recent": [self.summary(m) for m in recent],
            "standings": self._standings_payload(primary, {team_id}) if primary else None,
            "squad": json_safe(squad) if squad is not None else None,
            "news": [json_safe(n) for n in sorted(news, key=lambda n: n.published_at, reverse=True)[:10]],
            "freshness": fresh.freshness() if fresh else {"last_updated": None, "stale": True,
                                                          "reason": "Fixtures unavailable"},
        }

    def player(self, player_id: str) -> dict[str, Any]:
        try:
            player = self.gw.get(f"player:{player_id}", TTL_REFERENCE,
                                 lambda: self.provider.player(player_id)).value
        except NotSupported as exc:
            raise NotFound(str(exc)) from exc
        except Unavailable as exc:
            raise NotFound(str(exc)) from exc
        if player is None:
            raise NotFound(f"Unknown player {player_id}")
        try:
            perf = self.gw.get(f"perf:{player_id}", TTL_PAST,
                               lambda: self.provider.player_performances(player_id)).value
        except (Unavailable, NotSupported):
            perf = []
        team_name = self._team_name(player.team_id) if player.team_id else None
        return {"player": json_safe(player), "team_name": team_name,
                "recent_performances": json_safe(perf)}

    def search(self, query: str) -> dict[str, Any]:
        q = query.strip()
        if len(q) < 2:
            return {"query": q, "competitions": [], "teams": [], "players": []}
        try:
            res = self.gw.get(f"search:{q.lower()}", 3600, lambda: self.provider.search(q)).value
        except Unavailable as exc:
            return {"query": q, "competitions": [], "teams": [], "players": [], "error": str(exc)}
        return {"query": q, "competitions": json_safe(res.competitions), "teams": json_safe(res.teams),
                "players": json_safe(res.players)}

    def _news(self):
        def load():
            return list(self.provider.news()) + self.c.news.fetch_all()

        try:
            return self.gw.get("news", 600, load).value
        except Unavailable:
            return []

    def feed(self, teams: set[str], competitions: set[str], sports: set[Sport]) -> dict[str, Any]:
        items = self._news()
        personalized = bool(teams or competitions)

        def relevance(n) -> int:
            score = 0
            score += 3 * len(teams & set(n.team_ids))
            score += 2 * len(competitions & set(n.competition_ids))
            score += 1 if sports and n.sport in sports else 0
            return score

        if personalized:
            ranked = sorted(items, key=lambda n: (-relevance(n), -n.published_at.timestamp()))
        else:
            ranked = sorted(items, key=lambda n: -n.published_at.timestamp())
        payload = []
        for n in ranked[:40]:
            entry = json_safe(n)
            entry["relevant"] = relevance(n) > 0
            payload.append(entry)
        suggestions = None
        if not personalized:
            comps = list(self._competitions().values())
            suggestions = {"competitions": json_safe(comps[:8])}
        return {"personalized": personalized, "items": payload, "suggestions": suggestions,
                "demo": self.provider.is_demo}

    # ---- devices -------------------------------------------------------------

    def put_device(self, install_id: str, body: dict[str, Any]) -> dict[str, Any]:
        if not install_id or len(install_id) > 64:
            raise BadRequest("install_id must be 1–64 characters")
        follows = []
        for raw in body.get("follows", []):
            kind, target = raw.get("kind"), raw.get("id")
            if kind not in FOLLOW_KINDS or not target:
                raise BadRequest(f"Invalid follow {raw!r}")
            alerts = tuple(a for a in raw.get("alerts", []) if a in ALERT_KINDS)
            follows.append(Follow(kind, str(target), alerts))
        try:
            sports = [Sport(s) for s in body.get("preferred_sports", [])]
        except ValueError as exc:
            raise BadRequest(str(exc)) from exc
        device = Device(install_id=install_id, fcm_token=body.get("fcm_token") or None,
                        platform=body.get("platform", "android"),
                        alerts_enabled=bool(body.get("alerts_enabled", False)), follows=follows,
                        muted_match_ids=set(body.get("muted_match_ids", [])), preferred_sports=sports,
                        updated_at=self.c.clock())
        self.c.store.upsert_device(device)
        return {"install_id": install_id, "follows": len(follows), "alerts_enabled": device.alerts_enabled}

    def delete_device(self, install_id: str) -> None:
        self.c.store.delete_device(install_id)
