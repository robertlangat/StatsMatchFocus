from __future__ import annotations

import copy
import threading

from ..domain.models import Match, MatchEvent
from .base import DemoDataRejected, Device


class MemoryStore:
    """Thread-safe in-process store for demo mode and tests."""

    def __init__(self, allow_demo: bool = True):
        self.allow_demo = allow_demo
        self._lock = threading.RLock()
        self._matches: dict[str, Match] = {}
        self._events: dict[str, list[MatchEvent]] = {}
        self._devices: dict[str, Device] = {}
        self._sent: set[tuple[str, str]] = set()

    def get_match_state(self, match_id):
        with self._lock:
            match = self._matches.get(match_id)
            return (copy.copy(match) if match else None, list(self._events.get(match_id, [])))

    def save_match_state(self, match: Match, events: list[MatchEvent]) -> None:
        if match.is_demo and not self.allow_demo:
            raise DemoDataRejected(f"Refusing to store demo match {match.id} in production")
        with self._lock:
            self._matches[match.id] = copy.copy(match)
            self._events[match.id] = list(events)

    def reset_demo_matches(self) -> None:
        with self._lock:
            demo = [mid for mid, m in self._matches.items() if m.is_demo]
            for mid in demo:
                self._matches.pop(mid, None)
                self._events.pop(mid, None)
            self._sent = {(k, d) for (k, d) in self._sent if not k.startswith("demo-")}

    def upsert_device(self, device: Device) -> None:
        with self._lock:
            if device.fcm_token:
                for other in self._devices.values():
                    if other.install_id != device.install_id and other.fcm_token == device.fcm_token:
                        other.fcm_token = None  # a token belongs to one install only
            self._devices[device.install_id] = copy.deepcopy(device)

    def get_device(self, install_id):
        with self._lock:
            d = self._devices.get(install_id)
            return copy.deepcopy(d) if d else None

    def delete_device(self, install_id):
        with self._lock:
            self._devices.pop(install_id, None)

    def clear_token(self, fcm_token):
        with self._lock:
            for d in self._devices.values():
                if d.fcm_token == fcm_token:
                    d.fcm_token = None

    def devices_for(self, match_id, team_ids, competition_id):
        targets = {("match", match_id), ("competition", competition_id)}
        targets |= {("team", t) for t in team_ids}
        with self._lock:
            return [
                copy.deepcopy(d) for d in self._devices.values()
                if any((f.kind, f.target_id) in targets for f in d.follows)
            ]

    def claim_notification(self, dedup_key, install_id):
        with self._lock:
            key = (dedup_key, install_id)
            if key in self._sent:
                return False
            self._sent.add(key)
            return True

    def release_notification(self, dedup_key, install_id):
        with self._lock:
            self._sent.discard((dedup_key, install_id))

    def was_notified(self, dedup_key, install_id):
        with self._lock:
            return (dedup_key, install_id) in self._sent
