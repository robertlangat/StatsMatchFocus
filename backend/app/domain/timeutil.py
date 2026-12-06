"""UTC storage and local-day windows.

The backend stores and returns UTC only. When a client asks for "matches on
2026-12-06" it also sends its IANA zone, and the backend converts that local
calendar day into a half-open UTC interval. That way a 23:30 kickoff in
Nairobi lands on the right day for a fan in Nairobi and on the next day for a
fan in Honolulu.
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc


class InvalidTimezone(ValueError):
    pass


def utc_now() -> datetime:
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """Return ``value`` as an aware UTC datetime.

    Naive datetimes are rejected rather than guessed: a naive kickoff time is
    exactly the bug that shows a match an hour early after a DST change.
    """
    if value.tzinfo is None or value.tzinfo.utcoffset(value) is None:
        raise ValueError("naive datetime: provider times must carry an offset")
    return value.astimezone(UTC)


def parse_iso(value: str) -> datetime:
    """Parse ISO-8601 (``Z`` or offset) into aware UTC."""
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return ensure_utc(datetime.fromisoformat(text))


def from_epoch(seconds: int | float) -> datetime:
    return datetime.fromtimestamp(seconds, UTC)


def to_iso_utc(value: datetime) -> str:
    return ensure_utc(value).strftime("%Y-%m-%dT%H:%M:%SZ")


def zone(tz_name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name or "UTC")
    except (ZoneInfoNotFoundError, ValueError) as exc:
        raise InvalidTimezone(f"Unknown time zone: {tz_name!r}") from exc


def local_day_window(day: date, tz_name: str | None) -> tuple[datetime, datetime]:
    """Half-open [start, end) UTC interval covering ``day`` in ``tz_name``.

    Uses the zone's own midnight on both ends, so days that are 23 or 25 hours
    long because of a DST change are handled correctly.
    """
    tz = zone(tz_name)
    start_local = datetime.combine(day, time.min, tzinfo=tz)
    end_local = datetime.combine(day + timedelta(days=1), time.min, tzinfo=tz)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)


def local_date_of(instant: datetime, tz_name: str | None) -> date:
    return ensure_utc(instant).astimezone(zone(tz_name)).date()


def today_in(tz_name: str | None, now: datetime | None = None) -> date:
    return local_date_of(now or utc_now(), tz_name)
