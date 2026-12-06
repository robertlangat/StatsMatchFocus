from __future__ import annotations

from datetime import datetime, timedelta

import pytest

from app.config import Settings
from app.container import build_container
from app.domain.timeutil import UTC
from app.providers.demo import DemoProvider
from app.services.news import NewsService
from app.services.push import LoggingPushSender
from app.store.memory import MemoryStore


class FakeClock:
    def __init__(self, start: datetime):
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock() -> FakeClock:
    # 14:50 in Nairobi on the day this project was built.
    return FakeClock(datetime(2026, 12, 6, 11, 50, tzinfo=UTC))


@pytest.fixture
def container(clock):
    settings = Settings(app_mode="demo", provider="demo", poller_enabled=False)
    return build_container(settings, clock=clock, provider=DemoProvider(clock=clock),
                           store=MemoryStore(allow_demo=True), sender=LoggingPushSender(),
                           news=NewsService([]))
