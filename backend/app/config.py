"""Settings from environment variables (and an optional ``backend/.env`` file).

Secrets – the sports API key, the webhook secret and the Firebase service
account – are read here on the server only and never sent to the app.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent


class ConfigError(RuntimeError):
    pass


def load_dotenv(path: Path) -> None:
    """Minimal .env reader: KEY=VALUE lines, # comments, no interpolation.

    Values already present in the real environment win.
    """
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def _bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


def _int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    return int(raw) if raw not in (None, "") else default


@dataclass(frozen=True)
class Settings:
    app_mode: str = "demo"  # demo | production
    provider: str = "demo"  # demo | api_sports
    database_url: str | None = None
    api_sports_key: str | None = None
    api_sports_daily_quota: int = 100
    api_sports_per_minute: int = 10
    coverage_file: Path = BACKEND_DIR / "config" / "coverage.json"
    poller_enabled: bool = True
    poll_interval_seconds: int = 15
    stale_after_seconds: int = 90
    webhook_secret: str | None = None
    fcm_enabled: bool = False
    fcm_project_id: str | None = None
    fcm_service_account_file: str | None = None
    news_feeds: list[dict] = field(default_factory=list)
    demo_controls_enabled: bool = True

    @property
    def is_demo(self) -> bool:
        return self.app_mode == "demo"

    def validate(self) -> None:
        if self.app_mode not in ("demo", "production"):
            raise ConfigError("APP_MODE must be 'demo' or 'production'")
        if self.provider not in ("demo", "api_sports"):
            raise ConfigError("PROVIDER must be 'demo' or 'api_sports'")
        if self.app_mode == "production":
            if self.provider == "demo":
                raise ConfigError("Production mode cannot use the demo provider")
            if not self.database_url:
                raise ConfigError("Production mode requires DATABASE_URL (PostgreSQL)")
            if self.demo_controls_enabled:
                raise ConfigError("DEMO_CONTROLS_ENABLED must be false in production")
        if self.provider == "api_sports" and not self.api_sports_key:
            raise ConfigError("PROVIDER=api_sports requires API_SPORTS_KEY")
        if self.fcm_enabled and not (self.fcm_project_id and self.fcm_service_account_file):
            raise ConfigError("FCM_ENABLED requires FCM_PROJECT_ID and FCM_SERVICE_ACCOUNT_FILE")


def load_settings(env_file: Path | None = None) -> Settings:
    load_dotenv(env_file or BACKEND_DIR / ".env")
    mode = os.environ.get("APP_MODE", "demo").strip().lower()
    feeds_raw = os.environ.get("NEWS_FEEDS", "").strip()
    try:
        feeds = json.loads(feeds_raw) if feeds_raw else []
    except json.JSONDecodeError as exc:
        raise ConfigError("NEWS_FEEDS must be a JSON list") from exc
    coverage = os.environ.get("COVERAGE_FILE")
    settings = Settings(
        app_mode=mode,
        provider=os.environ.get("PROVIDER", "demo").strip().lower(),
        database_url=os.environ.get("DATABASE_URL") or None,
        api_sports_key=os.environ.get("API_SPORTS_KEY") or None,
        api_sports_daily_quota=_int("API_SPORTS_DAILY_QUOTA", 100),
        api_sports_per_minute=_int("API_SPORTS_PER_MINUTE", 10),
        coverage_file=Path(coverage) if coverage else BACKEND_DIR / "config" / "coverage.json",
        poller_enabled=_bool("POLLER_ENABLED", True),
        poll_interval_seconds=_int("POLL_INTERVAL_SECONDS", 15),
        stale_after_seconds=_int("STALE_AFTER_SECONDS", 90),
        webhook_secret=os.environ.get("WEBHOOK_SECRET") or None,
        fcm_enabled=_bool("FCM_ENABLED", False),
        fcm_project_id=os.environ.get("FCM_PROJECT_ID") or None,
        fcm_service_account_file=os.environ.get("FCM_SERVICE_ACCOUNT_FILE") or None,
        news_feeds=feeds,
        demo_controls_enabled=_bool("DEMO_CONTROLS_ENABLED", mode == "demo"),
    )
    settings.validate()
    return settings
