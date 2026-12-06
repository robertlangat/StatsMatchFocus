"""Factual text updates derived from match events.

Used when no licensed commentary feed exists. The text states facts from the
official event feed only (who, what, when, score); it does not invent colour.
"""

from __future__ import annotations

from .models import CommentaryEntry, EventType, MatchEvent, Side

DERIVED_SOURCE = "Derived from official match events"

_TEMPLATES = {
    EventType.MATCH_START: "The match is under way.",
    EventType.PERIOD_START: "{period} begins.",
    EventType.PERIOD_END: "{detail_or_end}",
    EventType.MATCH_END: "The match has finished.",
    EventType.GOAL: "Goal for {team}{by}{assist}.",
    EventType.OWN_GOAL: "Own goal{by}. {team} benefit.",
    EventType.PENALTY_GOAL: "Penalty scored for {team}{by}.",
    EventType.POWER_PLAY_GOAL: "Power-play goal for {team}{by}{assist}.",
    EventType.YELLOW_CARD: "Yellow card{for_player} ({team}).",
    EventType.RED_CARD: "Red card{for_player} ({team}).",
    EventType.SUBSTITUTION: "Substitution for {team}:{player_plain}{detail_sentence}",
    EventType.VAR_DECISION: "VAR: {detail}",
    EventType.TOUCHDOWN: "Touchdown {team}{by}.",
    EventType.FIELD_GOAL: "Field goal {team}{by}.",
    EventType.SAFETY: "Safety for {team}.",
    EventType.EXTRA_POINT: "Extra point good{by}.",
    EventType.TWO_POINT: "Two-point conversion{by}.",
    EventType.WICKET: "Wicket: {player}{detail_paren} ({team} batting).",
    EventType.SET_WON: "Set won by {team}.",
    EventType.BREAK_OF_SERVE: "Break of serve for {team}.",
    EventType.PENALTY: "Penalty{for_player} ({team}).",
}


def _describe(event: MatchEvent, home: str, away: str) -> str:
    team = home if event.side == Side.HOME else away if event.side == Side.AWAY else ""
    player = event.player_name or "Unnamed player"
    values = {
        "team": team or "—",
        "by": f" – {event.player_name}" if event.player_name else "",
        "assist": f", assisted by {event.assist_player_name}" if event.assist_player_name else "",
        "for_player": f" for {event.player_name}" if event.player_name else "",
        "player": player,
        "player_plain": f" {event.player_name} on." if event.player_name else "",
        "detail": event.detail or "decision made",
        "detail_paren": f", {event.detail}" if event.detail else "",
        "detail_sentence": f" {event.detail}." if event.detail else "",
        "detail_or_end": event.detail or "End of period.",
        "period": event.period or "Next period",
    }
    template = _TEMPLATES.get(event.type, "{detail}")
    return template.format(**values)


def derive_commentary(events: list[MatchEvent], home: str, away: str) -> list[CommentaryEntry]:
    entries: list[CommentaryEntry] = []
    for event in events:
        text = _describe(event, home, away)
        if event.retracted:
            reason = event.retraction_reason or "removed by the official feed"
            text = f"{text} — Cancelled: {reason}."
        entries.append(CommentaryEntry(
            id=f"derived-{event.id}", match_id=event.match_id, clock=event.clock,
            sort_key=event.sort_key, text=text, source=DERIVED_SOURCE, event_id=event.id,
            retracted=event.retracted))
    return entries


def merge_commentary(licensed: list[CommentaryEntry] | None, derived: list[CommentaryEntry]
                     ) -> tuple[list[CommentaryEntry], str]:
    """Licensed commentary when present (plus derived entries for retractions it
    may not mention); otherwise the derived timeline. Newest first."""
    if licensed:
        from dataclasses import replace

        retracted_ids = {d.event_id for d in derived if d.retracted}
        # A licensed line about a goal later ruled out is kept but flagged.
        marked = [replace(e, retracted=True) if e.event_id in retracted_ids else e for e in licensed]
        corrections = [d for d in derived if d.retracted]
        merged = sorted(marked + corrections, key=lambda x: (x.sort_key, x.id), reverse=True)
        return merged, "licensed"
    return sorted(derived, key=lambda x: (x.sort_key, x.id), reverse=True), "derived"
