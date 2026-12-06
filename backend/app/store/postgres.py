"""PostgreSQL store (psycopg 3). Used in production and optionally in demo."""

from __future__ import annotations

import json
from contextlib import contextmanager
from pathlib import Path

from ..domain.models import Match, MatchEvent, Sport
from ..domain.serde import event_from_dict, event_to_dict, match_from_dict, match_to_dict
from .base import DemoDataRejected, Device, Follow

SCHEMA_FILE = Path(__file__).with_name("schema.sql")

SQL_GET_MATCH = "SELECT payload FROM match_state WHERE match_id = %s"
SQL_GET_EVENTS = "SELECT payload FROM match_event WHERE match_id = %s ORDER BY sort_key, event_id"
SQL_UPSERT_MATCH = """
INSERT INTO match_state (match_id, sport, competition_id, start_time_utc, status, payload,
                         provider_updated_at, is_demo, updated_at)
VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, now())
ON CONFLICT (match_id) DO UPDATE SET
    sport = EXCLUDED.sport, competition_id = EXCLUDED.competition_id,
    start_time_utc = EXCLUDED.start_time_utc, status = EXCLUDED.status,
    payload = EXCLUDED.payload, provider_updated_at = EXCLUDED.provider_updated_at,
    is_demo = EXCLUDED.is_demo, updated_at = now()
"""
SQL_UPSERT_EVENT = """
INSERT INTO match_event (match_id, event_id, sort_key, retracted, revision, payload)
VALUES (%s, %s, %s, %s, %s, %s::jsonb)
ON CONFLICT (match_id, event_id) DO UPDATE SET
    sort_key = EXCLUDED.sort_key, retracted = EXCLUDED.retracted,
    revision = EXCLUDED.revision, payload = EXCLUDED.payload
"""
SQL_UPSERT_DEVICE = """
INSERT INTO device (install_id, fcm_token, platform, alerts_enabled, preferred_sports,
                    muted_match_ids, updated_at)
VALUES (%s, %s, %s, %s, %s, %s, now())
ON CONFLICT (install_id) DO UPDATE SET
    fcm_token = EXCLUDED.fcm_token, platform = EXCLUDED.platform,
    alerts_enabled = EXCLUDED.alerts_enabled, preferred_sports = EXCLUDED.preferred_sports,
    muted_match_ids = EXCLUDED.muted_match_ids, updated_at = now()
"""
SQL_RELEASE_TOKEN = "UPDATE device SET fcm_token = NULL WHERE fcm_token = %s AND install_id <> %s"
SQL_DELETE_FOLLOWS = "DELETE FROM device_follow WHERE install_id = %s"
SQL_INSERT_FOLLOW = "INSERT INTO device_follow (install_id, kind, target_id, alerts) VALUES (%s, %s, %s, %s)"
SQL_GET_DEVICE = """
SELECT install_id, fcm_token, platform, alerts_enabled, preferred_sports, muted_match_ids, updated_at
FROM device WHERE install_id = %s
"""
SQL_GET_FOLLOWS = "SELECT kind, target_id, alerts FROM device_follow WHERE install_id = %s"
SQL_DELETE_DEVICE = "DELETE FROM device WHERE install_id = %s"
SQL_CLEAR_TOKEN = "UPDATE device SET fcm_token = NULL WHERE fcm_token = %s"
SQL_DEVICES_FOR = """
SELECT DISTINCT install_id FROM device_follow
WHERE (kind = 'match' AND target_id = %s)
   OR (kind = 'competition' AND target_id = %s)
   OR (kind = 'team' AND target_id = ANY(%s))
"""
SQL_CLAIM = """
INSERT INTO notification_log (dedup_key, install_id) VALUES (%s, %s)
ON CONFLICT DO NOTHING RETURNING 1
"""
SQL_RELEASE = "DELETE FROM notification_log WHERE dedup_key = %s AND install_id = %s"
SQL_RESET_DEMO_MATCHES = "DELETE FROM match_state WHERE is_demo"
SQL_RESET_DEMO_LOG = "DELETE FROM notification_log WHERE dedup_key LIKE 'demo-%'"
SQL_WAS_NOTIFIED ="SELECT 1 FROM notification_log WHERE dedup_key = %s AND install_id = %s"


class PostgresStore:
    def __init__(self, dsn: str, allow_demo: bool):
        try:
            from psycopg_pool import ConnectionPool
        except ImportError as exc:  # pragma: no cover - depends on deployment
            raise RuntimeError("Install psycopg[binary] and psycopg-pool to use PostgreSQL") from exc
        self.allow_demo = allow_demo
        self._pool = ConnectionPool(dsn, min_size=1, max_size=10, open=True)
        with self._conn() as conn:
            conn.execute(SCHEMA_FILE.read_text(encoding="utf-8"))

    @contextmanager
    def _conn(self):
        with self._pool.connection() as conn:
            yield conn

    def close(self) -> None:
        self._pool.close()

    # ---- matches ----------------------------------------------------------

    def get_match_state(self, match_id):
        with self._conn() as conn:
            row = conn.execute(SQL_GET_MATCH, (match_id,)).fetchone()
            if row is None:
                return None, []
            events = conn.execute(SQL_GET_EVENTS, (match_id,)).fetchall()
        return match_from_dict(row[0]), [event_from_dict(e[0]) for e in events]

    def save_match_state(self, match: Match, events: list[MatchEvent]) -> None:
        if match.is_demo and not self.allow_demo:
            raise DemoDataRejected(f"Refusing to store demo match {match.id} in production")
        with self._conn() as conn, conn.transaction():
            conn.execute(SQL_UPSERT_MATCH, (
                match.id, match.sport.value, match.competition_id, match.start_time_utc,
                match.status.value, json.dumps(match_to_dict(match)), match.provider_updated_at,
                match.is_demo,
            ))
            for e in events:
                conn.execute(SQL_UPSERT_EVENT, (
                    match.id, e.id, e.sort_key, e.retracted, e.revision, json.dumps(event_to_dict(e))))

    def reset_demo_matches(self) -> None:
        if not self.allow_demo:
            raise DemoDataRejected("Demo reset is disabled in production")
        with self._conn() as conn, conn.transaction():
            conn.execute(SQL_RESET_DEMO_MATCHES)
            conn.execute(SQL_RESET_DEMO_LOG)

    # ---- devices ----------------------------------------------------------

    def upsert_device(self, device: Device) -> None:
        with self._conn() as conn, conn.transaction():
            if device.fcm_token:
                conn.execute(SQL_RELEASE_TOKEN, (device.fcm_token, device.install_id))
            conn.execute(SQL_UPSERT_DEVICE, (
                device.install_id, device.fcm_token, device.platform, device.alerts_enabled,
                [s.value for s in device.preferred_sports], sorted(device.muted_match_ids)))
            conn.execute(SQL_DELETE_FOLLOWS, (device.install_id,))
            for f in device.follows:
                conn.execute(SQL_INSERT_FOLLOW, (device.install_id, f.kind, f.target_id, list(f.alerts)))

    def get_device(self, install_id):
        with self._conn() as conn:
            row = conn.execute(SQL_GET_DEVICE, (install_id,)).fetchone()
            if row is None:
                return None
            follows = conn.execute(SQL_GET_FOLLOWS, (install_id,)).fetchall()
        return Device(
            install_id=row[0], fcm_token=row[1], platform=row[2], alerts_enabled=row[3],
            preferred_sports=[Sport(s) for s in row[4]], muted_match_ids=set(row[5]),
            updated_at=row[6], follows=[Follow(k, t, tuple(a)) for k, t, a in follows],
        )

    def delete_device(self, install_id):
        with self._conn() as conn:
            conn.execute(SQL_DELETE_DEVICE, (install_id,))

    def clear_token(self, fcm_token):
        with self._conn() as conn:
            conn.execute(SQL_CLEAR_TOKEN, (fcm_token,))

    def devices_for(self, match_id, team_ids, competition_id):
        with self._conn() as conn:
            ids = [r[0] for r in conn.execute(SQL_DEVICES_FOR, (match_id, competition_id, list(team_ids)))]
        devices = (self.get_device(i) for i in ids)
        return [d for d in devices if d is not None]

    # ---- notification log -------------------------------------------------

    def claim_notification(self, dedup_key, install_id):
        with self._conn() as conn:
            return conn.execute(SQL_CLAIM, (dedup_key, install_id)).fetchone() is not None

    def release_notification(self, dedup_key, install_id):
        with self._conn() as conn:
            conn.execute(SQL_RELEASE, (dedup_key, install_id))

    def was_notified(self, dedup_key, install_id):
        with self._conn() as conn:
            return conn.execute(SQL_WAS_NOTIFIED, (dedup_key, install_id)).fetchone() is not None
