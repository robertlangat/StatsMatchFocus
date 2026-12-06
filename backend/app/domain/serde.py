"""Round-trippable dict form of Match / MatchEvent (stored as JSONB)."""

from __future__ import annotations

from typing import Any

from .models import (
    AudioSource,
    EventType,
    Match,
    MatchEvent,
    MatchStatus,
    PeriodScore,
    Score,
    Side,
    Sport,
    json_safe,
)
from .timeutil import parse_iso


def match_to_dict(match: Match) -> dict[str, Any]:
    return json_safe(match)


def match_from_dict(d: dict[str, Any]) -> Match:
    def dt(key: str):
        return parse_iso(d[key]) if d.get(key) else None

    audio = d.get("audio")
    return Match(
        id=d["id"],
        sport=Sport(d["sport"]),
        competition_id=d["competition_id"],
        home_team_id=d["home_team_id"],
        away_team_id=d["away_team_id"],
        start_time_utc=parse_iso(d["start_time_utc"]),
        status=MatchStatus(d["status"]),
        score=Score(d["score"]["home"], d["score"]["away"]),
        period_scores=[PeriodScore(**p) for p in d.get("period_scores", [])],
        clock=d.get("clock"),
        period_label=d.get("period_label"),
        status_detail=d.get("status_detail"),
        situation=d.get("situation"),
        original_start_time_utc=dt("original_start_time_utc"),
        venue=d.get("venue"),
        round=d.get("round"),
        has_commentary=d.get("has_commentary", False),
        has_lineups=d.get("has_lineups", False),
        has_statistics=d.get("has_statistics", False),
        audio=AudioSource(**audio) if audio else None,
        is_demo=d.get("is_demo", False),
        provider_updated_at=dt("provider_updated_at"),
        home_name=d.get("home_name"),
        away_name=d.get("away_name"),
        home_short=d.get("home_short"),
        away_short=d.get("away_short"),
        competition_name=d.get("competition_name"),
    )


def event_to_dict(event: MatchEvent) -> dict[str, Any]:
    return json_safe(event)


def event_from_dict(d: dict[str, Any]) -> MatchEvent:
    data = dict(d)
    data["type"] = EventType(data["type"])
    data["side"] = Side(data["side"]) if data.get("side") else None
    return MatchEvent(**data)
