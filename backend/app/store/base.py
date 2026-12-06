"""Persistence contract. ``MemoryStore`` backs demo runs and tests;
``PostgresStore`` backs production."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Protocol

from ..domain.models import Match, MatchEvent, Sport

FOLLOW_KINDS = ("team", "match", "competition", "player")

# Alert kinds a follower can opt into. Corrections are not listed: a device
# always hears about a correction to an alert it actually received.
ALERT_KINDS = (
    "match_start",
    "goal",
    "touchdown",
    "other_score",
    "red_card",
    "final_score",
    "status_change",
)
DEFAULT_ALERTS = ("match_start", "goal", "touchdown", "red_card", "final_score", "status_change")


class DemoDataRejected(RuntimeError):
    """Raised when demo records would be written to a production store."""


@dataclass(frozen=True)
class Follow:
    kind: str
    target_id: str
    alerts: tuple[str, ...] = DEFAULT_ALERTS


@dataclass
class Device:
    install_id: str
    fcm_token: str | None
    platform: str = "android"
    alerts_enabled: bool = False
    follows: list[Follow] = field(default_factory=list)
    muted_match_ids: set[str] = field(default_factory=set)
    preferred_sports: list[Sport] = field(default_factory=list)
    updated_at: datetime | None = None


class Store(Protocol):
    def get_match_state(self, match_id: str) -> tuple[Match | None, list[MatchEvent]]: ...

    def save_match_state(self, match: Match, events: list[MatchEvent]) -> None: ...

    def upsert_device(self, device: Device) -> None: ...

    def get_device(self, install_id: str) -> Device | None: ...

    def delete_device(self, install_id: str) -> None: ...

    def clear_token(self, fcm_token: str) -> None: ...

    def devices_for(self, match_id: str, team_ids: list[str], competition_id: str) -> list[Device]: ...

    def claim_notification(self, dedup_key: str, install_id: str) -> bool:
        """Atomically record that ``dedup_key`` went to ``install_id``.

        Returns False if it was already claimed: the caller must not send.
        """
        ...

    def release_notification(self, dedup_key: str, install_id: str) -> None:
        """Undo a claim after a send that definitely failed, so a retry can send."""
        ...

    def was_notified(self, dedup_key: str, install_id: str) -> bool: ...

    def reset_demo_matches(self) -> None: ...
