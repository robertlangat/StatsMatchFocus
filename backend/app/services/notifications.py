"""Turn reconciled match changes into push alerts, exactly once per device.

Deduplication happens at three layers:

1. ``reconcile`` ignores identical resends, duplicate events inside a payload
   and snapshots older than the one already applied.
2. Every alert has a deterministic ``dedup_key`` (match + event + kind), and
   ``Store.claim_notification`` records (key, device) atomically before
   sending, so a retried webhook, a second poller or a restart cannot send it
   twice.
3. The app keeps recently shown keys and drops repeats, which covers the rare
   case where FCM delivers a message twice.

Corrections (a goal ruled out by VAR, a touchdown overturned, a score fixed by
the provider) are only sent to devices that actually received the original
alert, and reuse its notification ``tag`` so Android replaces the wrong
notification instead of stacking a second one.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

from ..domain.match_state import EventChange, ReconcileResult
from ..domain.models import EventType, Match, MatchStatus, Side, Sport
from ..domain.timeutil import to_iso_utc
from ..store.base import Device, Store
from .push import PushMessage, PushSender

log = logging.getLogger(__name__)

GOAL_TYPES = {EventType.GOAL, EventType.OWN_GOAL, EventType.PENALTY_GOAL, EventType.POWER_PLAY_GOAL}
EVENT_ALERT_KIND = {
    **{t: "goal" for t in GOAL_TYPES},
    EventType.TOUCHDOWN: "touchdown",
    EventType.FIELD_GOAL: "other_score",
    EventType.SAFETY: "other_score",
    EventType.RED_CARD: "red_card",
}
SCORE_KINDS = {"goal", "touchdown", "other_score"}

START_WORD = {
    Sport.FOOTBALL: "Kick-off",
    Sport.AMERICAN_FOOTBALL: "Kickoff",
    Sport.BASKETBALL: "Tip-off",
    Sport.ICE_HOCKEY: "Puck drop",
    Sport.TENNIS: "Match under way",
    Sport.CRICKET: "Play under way",
}
FINAL_WORD = {Sport.FOOTBALL: "Full time", Sport.CRICKET: "Result"}
RETRACT_TITLE = {
    "goal": "Goal ruled out",
    "touchdown": "Touchdown overturned",
    "other_score": "Score overturned",
    "red_card": "Red card rescinded",
}


@dataclass(frozen=True)
class MatchNames:
    home: str
    away: str
    competition: str


@dataclass(frozen=True)
class Alert:
    kind: str
    dedup_key: str
    match_id: str
    title: str
    body: str
    tag: str
    event_id: str | None = None
    corrects_key: str | None = None


def _score_line(match: Match, names: MatchNames) -> str:
    h, a = match.score.home, match.score.away
    if h is None or a is None:
        return f"{names.home} v {names.away}"
    return f"{names.home} {h}–{a} {names.away}"


def _team(side: Side | None, names: MatchNames) -> str:
    if side == Side.HOME:
        return names.home
    if side == Side.AWAY:
        return names.away
    return ""


def _event_alert(change: EventChange, match: Match, names: MatchNames) -> Alert | None:
    event = change.event
    kind = EVENT_ALERT_KIND.get(event.type)
    if kind is None:
        return None
    base_key = f"{match.id}:{event.id}:{kind}"
    tag = f"{match.id}:{event.id}"
    who = f"{event.player_name} " if event.player_name else ""
    when = f"({event.clock})" if event.clock else ""
    team = _team(event.side, names)

    if change.kind == "added" and not event.retracted:
        label = {"goal": "Goal", "touchdown": "Touchdown", "other_score": "Score", "red_card": "Red card"}[kind]
        if event.type == EventType.OWN_GOAL:
            label = "Own goal"
        title = f"{label} – {team}" if team else label
        body = f"{_score_line(match, names)} · {who}{when}".strip()
        if kind == "red_card":
            body = f"{who}{when} · {_score_line(match, names)}".strip()
        return Alert(kind, base_key, match.id, title, body, tag, event.id)

    if change.kind == "reinstated":
        title = f"Decision reversed – {team}" if team else "Decision reversed"
        body = f"{_score_line(match, names)} · {who}{when}".strip()
        return Alert(kind, f"{base_key}:reinstated:{event.revision}", match.id, title, body, tag, event.id,
                     corrects_key=base_key)

    if change.kind == "retracted":
        reason = event.retraction_reason or "Removed by the official data feed"
        body = f"{_score_line(match, names)} · {reason}"
        return Alert(kind, f"{base_key}:retracted:{event.revision}", match.id, RETRACT_TITLE[kind], body,
                     tag, event.id, corrects_key=base_key)
    return None


def plan_alerts(result: ReconcileResult, names: MatchNames) -> list[Alert]:
    """Alerts for one reconcile result. A match seen for the first time only
    seeds state: we never replay a backlog of old goals as fresh alerts."""
    if result.ignored_as_stale or result.previous_status is None:
        return []
    match = result.match
    alerts: list[Alert] = []
    mid = match.id

    if result.status_changed:
        old, new = result.previous_status, match.status
        if old == MatchStatus.SCHEDULED and new in (MatchStatus.LIVE, MatchStatus.BREAK):
            alerts.append(Alert("match_start", f"{mid}:start", mid, START_WORD[match.sport],
                                f"{names.home} v {names.away} · {names.competition}", f"{mid}:status"))
        elif new == MatchStatus.FINISHED:
            title = FINAL_WORD.get(match.sport, "Final")
            alerts.append(Alert("final_score", f"{mid}:final:{match.score.home}-{match.score.away}", mid,
                                title, _score_line(match, names), f"{mid}:status"))
        elif new in (MatchStatus.POSTPONED, MatchStatus.CANCELLED, MatchStatus.SUSPENDED):
            word = new.value.capitalize()
            alerts.append(Alert("status_change", f"{mid}:status:{new.value}", mid,
                                f"{word}: {names.home} v {names.away}",
                                match.status_detail or names.competition, f"{mid}:status"))

    if result.rescheduled and match.status == MatchStatus.SCHEDULED:
        alerts.append(Alert("status_change", f"{mid}:resched:{to_iso_utc(match.start_time_utc)}", mid,
                            f"Rescheduled: {names.home} v {names.away}",
                            "New start time – open the match for details", f"{mid}:status"))

    retracted_scores = False
    for change in result.changes:
        alert = _event_alert(change, match, names)
        if alert is not None:
            alerts.append(alert)
            retracted_scores |= change.kind == "retracted" and alert.kind in SCORE_KINDS

    if result.score_corrected and not retracted_scores:
        # The provider lowered a score without telling us which event was wrong.
        alerts.append(Alert("score_correction",
                            f"{mid}:score-fix:{match.score.home}-{match.score.away}", mid,
                            "Score corrected", _score_line(match, names), f"{mid}:score"))
    return alerts


@dataclass
class DispatchReport:
    sent: int = 0
    duplicates: int = 0
    filtered: int = 0
    failed: int = 0
    details: list[str] = field(default_factory=list)


def _wants(device: Device, match: Match, kind: str) -> bool:
    relevant = {("match", match.id), ("competition", match.competition_id),
                ("team", match.home_team_id), ("team", match.away_team_id)}
    enabled: set[str] = set()
    for f in device.follows:
        if (f.kind, f.target_id) in relevant:
            enabled |= set(f.alerts)
    if kind == "score_correction":
        return bool(enabled & SCORE_KINDS)
    return kind in enabled


class NotificationDispatcher:
    def __init__(self, store: Store, sender: PushSender):
        self.store = store
        self.sender = sender

    def dispatch(self, match: Match, alerts: list[Alert]) -> DispatchReport:
        report = DispatchReport()
        if not alerts:
            return report
        devices = self.store.devices_for(match.id, [match.home_team_id, match.away_team_id],
                                         match.competition_id)
        for alert in alerts:
            for device in devices:
                if not device.alerts_enabled or not device.fcm_token or match.id in device.muted_match_ids:
                    report.filtered += 1
                    continue
                if alert.corrects_key is not None:
                    # Only correct what this device was actually told.
                    if not self.store.was_notified(alert.corrects_key, device.install_id):
                        report.filtered += 1
                        continue
                elif not _wants(device, match, alert.kind):
                    report.filtered += 1
                    continue
                if not self.store.claim_notification(alert.dedup_key, device.install_id):
                    report.duplicates += 1
                    continue
                result = self.sender.send(device.fcm_token, self._message(match, alert))
                if result.ok:
                    report.sent += 1
                    report.details.append(f"{device.install_id}:{alert.dedup_key}")
                    continue
                report.failed += 1
                if result.invalid_token:
                    self.store.clear_token(device.fcm_token)
                else:
                    self.store.release_notification(alert.dedup_key, device.install_id)
                log.warning("push failed for %s: %s", device.install_id, result.error)
        return report

    @staticmethod
    def _message(match: Match, alert: Alert) -> PushMessage:
        data = {
            "type": "match_alert",
            "kind": alert.kind,
            "match_id": match.id,
            "sport": match.sport.value,
            "title": alert.title,
            "body": alert.body,
            "dedup_key": alert.dedup_key,
            "tag": alert.tag,
            "deep_link": f"statsmatchfocus://match/{match.id}",
        }
        if alert.corrects_key:
            data["corrects_key"] = alert.corrects_key
        if match.is_demo:
            data["demo"] = "true"
        return PushMessage(data=data, ttl_seconds=3600)
