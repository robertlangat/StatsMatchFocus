-- StatsMatchFocus PostgreSQL schema. Idempotent: safe to run on every start.
-- All timestamps are TIMESTAMPTZ and written in UTC.

CREATE TABLE IF NOT EXISTS match_state (
    match_id            TEXT PRIMARY KEY,
    sport               TEXT        NOT NULL,
    competition_id      TEXT        NOT NULL,
    start_time_utc      TIMESTAMPTZ NOT NULL,
    status              TEXT        NOT NULL,
    payload             JSONB       NOT NULL,
    provider_updated_at TIMESTAMPTZ,
    is_demo             BOOLEAN     NOT NULL DEFAULT FALSE,
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS match_state_start_idx ON match_state (start_time_utc);
CREATE INDEX IF NOT EXISTS match_state_status_idx ON match_state (status);

CREATE TABLE IF NOT EXISTS match_event (
    match_id   TEXT    NOT NULL REFERENCES match_state (match_id) ON DELETE CASCADE,
    event_id   TEXT    NOT NULL,
    sort_key   INTEGER NOT NULL,
    retracted  BOOLEAN NOT NULL DEFAULT FALSE,
    revision   INTEGER NOT NULL DEFAULT 1,
    payload    JSONB   NOT NULL,
    PRIMARY KEY (match_id, event_id)
);

CREATE TABLE IF NOT EXISTS device (
    install_id       TEXT PRIMARY KEY,
    fcm_token        TEXT UNIQUE,
    platform         TEXT        NOT NULL DEFAULT 'android',
    alerts_enabled   BOOLEAN     NOT NULL DEFAULT FALSE,
    preferred_sports TEXT[]      NOT NULL DEFAULT '{}',
    muted_match_ids  TEXT[]      NOT NULL DEFAULT '{}',
    updated_at       TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS device_follow (
    install_id TEXT   NOT NULL REFERENCES device (install_id) ON DELETE CASCADE,
    kind       TEXT   NOT NULL CHECK (kind IN ('team', 'match', 'competition', 'player')),
    target_id  TEXT   NOT NULL,
    alerts     TEXT[] NOT NULL DEFAULT '{}',
    PRIMARY KEY (install_id, kind, target_id)
);
CREATE INDEX IF NOT EXISTS device_follow_target_idx ON device_follow (kind, target_id);

-- One row per (alert, device). The primary key is what makes retries and
-- repeated provider updates unable to send the same alert twice.
CREATE TABLE IF NOT EXISTS notification_log (
    dedup_key  TEXT        NOT NULL,
    install_id TEXT        NOT NULL,
    sent_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (dedup_key, install_id)
);
CREATE INDEX IF NOT EXISTS notification_log_sent_idx ON notification_log (sent_at);
