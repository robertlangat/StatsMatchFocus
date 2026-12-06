"""Wires settings, provider, store, cache, pipeline and services together."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Callable

from .config import Settings
from .domain.timeutil import utc_now
from .providers.base import SportsDataProvider
from .services.gateway import ProviderGateway
from .services.news import NewsService
from .services.notifications import NotificationDispatcher
from .services.pipeline import LiveRefresher, MatchPipeline
from .services.push import FcmSender, LoggingPushSender, PushSender
from .services.queries import Queries
from .services.quota import Backoff, QuotaGuard
from .store.base import Store
from .store.memory import MemoryStore

log = logging.getLogger(__name__)


@dataclass
class Container:
    settings: Settings
    clock: Callable[[], datetime]
    provider: SportsDataProvider
    store: Store
    gateway: ProviderGateway
    sender: PushSender
    dispatcher: NotificationDispatcher
    pipeline: MatchPipeline
    refresher: LiveRefresher
    news: NewsService
    queries: Queries = None  # type: ignore[assignment]


def build_container(settings: Settings, clock: Callable[[], datetime] = utc_now,
                    provider: SportsDataProvider | None = None, store: Store | None = None,
                    sender: PushSender | None = None, news: NewsService | None = None) -> Container:
    quota = None
    if provider is None:
        if settings.provider == "demo":
            from .providers.demo import DemoProvider

            provider = DemoProvider(clock=clock)
        else:
            from .providers.api_sports import ApiSportsProvider

            quota = QuotaGuard(settings.api_sports_daily_quota, settings.api_sports_per_minute, clock=clock)
            provider = ApiSportsProvider(settings.api_sports_key or "", settings.coverage_file, clock=clock,
                                         on_quota=quota.observe_remaining)
    if store is None:
        if settings.database_url:
            from .store.postgres import PostgresStore

            store = PostgresStore(settings.database_url, allow_demo=settings.is_demo)
        else:
            store = MemoryStore(allow_demo=settings.is_demo)
    if sender is None:
        if settings.fcm_enabled:
            sender = FcmSender(settings.fcm_project_id or "", settings.fcm_service_account_file or "")
        else:
            sender = LoggingPushSender()
    gateway = ProviderGateway(provider, quota=quota, backoff=Backoff(clock=clock), clock=clock,
                              stale_after_seconds=settings.stale_after_seconds)
    dispatcher = NotificationDispatcher(store, sender)
    container = Container(settings=settings, clock=clock, provider=provider, store=store, gateway=gateway,
                          sender=sender, dispatcher=dispatcher, pipeline=None,  # type: ignore[arg-type]
                          refresher=None, news=news or NewsService(settings.news_feeds))  # type: ignore[arg-type]
    container.queries = Queries(container)
    container.pipeline = MatchPipeline(gateway, store, dispatcher, container.queries.names)
    container.refresher = LiveRefresher(container.pipeline, gateway, clock, settings.poll_interval_seconds)
    return container
