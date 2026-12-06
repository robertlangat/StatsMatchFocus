"""Emit a psql script that applies schema.sql twice and exercises every SQL
statement PostgresStore uses, with assertions. Needs only psql, no driver:

    python scripts/verify_postgres_sql.py | psql -v ON_ERROR_STOP=1 "$DATABASE_URL"
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.store import postgres as pg  # noqa: E402


def prepare(name: str, sql: str) -> str:
    n = 0

    def repl(_):
        nonlocal n
        n += 1
        return f"${n}"

    return f"PREPARE {name} AS {re.sub(r'%s', repl, sql.strip())};"


def lit(v) -> str:
    if v is None:
        return "NULL"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, (int, float)):
        return str(v)
    if isinstance(v, list):
        return "ARRAY[" + ",".join(lit(x) for x in v) + "]::text[]" if v else "'{}'::text[]"
    return "'" + str(v).replace("'", "''") + "'"


def execute(name: str, *args) -> str:
    return f"EXECUTE {name}({', '.join(lit(a) for a in args)});" if args else f"EXECUTE {name};"


def check(sql: str, message: str) -> str:
    return (f"DO $$ BEGIN IF NOT ({sql}) THEN RAISE EXCEPTION '{message}'; END IF; END $$;")


def main() -> None:
    schema = pg.SCHEMA_FILE.read_text()
    out = ["\\set QUIET on", schema, schema]  # twice: must be idempotent
    statements = {name: value for name, value in vars(pg).items() if name.startswith("SQL_")}
    for name, sql in statements.items():
        out.append(prepare(name.lower(), sql))
    payload = '{"id": "m1"}'
    out += [
        execute("sql_upsert_match", "m1", "football", "c1", "2026-12-06T12:00:00Z", "live", payload,
                "2026-12-06T12:01:00Z", False),
        execute("sql_upsert_match", "m1", "football", "c1", "2026-12-06T12:00:00Z", "finished", payload,
                "2026-12-06T13:01:00Z", False),
        check("(SELECT status FROM match_state WHERE match_id = 'm1') = 'finished'", "match upsert failed"),
        execute("sql_upsert_event", "m1", "e1", 600, False, 1, '{"id": "e1"}'),
        execute("sql_upsert_event", "m1", "e1", 600, True, 2, '{"id": "e1", "retracted": true}'),
        check("(SELECT retracted AND revision = 2 FROM match_event WHERE event_id = 'e1')", "event upsert failed"),
        execute("sql_get_match", "m1"),
        execute("sql_get_events", "m1"),
        execute("sql_upsert_device", "d1", "tok", "android", True, ["football"], []),
        execute("sql_release_token", "tok", "d2"),
        execute("sql_upsert_device", "d2", "tok2", "android", True, [], ["m1"]),
        execute("sql_delete_follows", "d1"),
        execute("sql_insert_follow", "d1", "team", "t1", ["goal", "red_card"]),
        execute("sql_insert_follow", "d2", "match", "m1", ["goal"]),
        execute("sql_get_device", "d1"),
        execute("sql_get_follows", "d1"),
        "CREATE TEMP TABLE hits AS " + execute("sql_devices_for", "m1", "c1", ["t1", "t9"]).replace(";", "") + ";",
        check("(SELECT count(*) FROM hits) = 2", "devices_for should match the team and the match follower"),
        execute("sql_claim", "m1:e1:goal", "d1"),
        "\\echo (the second claim below must print 0 rows)",
        execute("sql_claim", "m1:e1:goal", "d1"),
        check("(SELECT count(*) FROM notification_log) = 1", "duplicate claim must not insert"),
        execute("sql_was_notified", "m1:e1:goal", "d1"),
        execute("sql_release", "m1:e1:goal", "d1"),
        check("NOT EXISTS (SELECT 1 FROM notification_log)", "release failed"),
        execute("sql_clear_token", "tok2"),
        check("(SELECT fcm_token IS NULL FROM device WHERE install_id = 'd2')", "clear token failed"),
        execute("sql_upsert_match", "demo-x", "football", "c1", "2026-12-06T12:00:00Z", "live", payload, None, True),
        execute("sql_reset_demo_matches"),
        execute("sql_reset_demo_log"),
        check("NOT EXISTS (SELECT 1 FROM match_state WHERE is_demo)", "demo reset failed"),
        execute("sql_delete_device", "d1"),
        check("NOT EXISTS (SELECT 1 FROM device_follow WHERE install_id = 'd1')", "follow cascade failed"),
        "\\echo ALL POSTGRES CHECKS PASSED",
    ]
    print("\n".join(out))


if __name__ == "__main__":
    main()
