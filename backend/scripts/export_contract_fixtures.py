"""Write real API responses (demo mode, fixed clock) for the Android parser tests.

    python scripts/export_contract_fixtures.py ../android/core/src/test/resources/fixtures

Re-run after changing a response shape; the Kotlin ApiParserTest then checks
that the app still reads every field it relies on.
"""

from __future__ import annotations

import json
import sys
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.config import Settings  # noqa: E402
from app.container import build_container  # noqa: E402
from app.domain.models import json_safe  # noqa: E402
from app.domain.timeutil import UTC  # noqa: E402
from app.providers.demo import DemoProvider  # noqa: E402
from app.services.news import NewsService  # noqa: E402
from app.services.push import LoggingPushSender  # noqa: E402
from app.store.memory import MemoryStore  # noqa: E402


def main(out_dir: str) -> None:
    def clock():
        return datetime(2026, 12, 6, 11, 50, tzinfo=UTC)

    c = build_container(Settings(poller_enabled=False), clock=clock, provider=DemoProvider(clock=clock),
                        store=MemoryStore(), sender=LoggingPushSender(), news=NewsService([]))
    c.refresher.tick()
    demo = c.provider
    assert isinstance(demo, DemoProvider)
    for _ in range(5):  # through the VAR-overturned goal
        demo.advance("demo-fb-live-1")
        c.pipeline.ingest(demo.match_snapshot("demo-fb-live-1"))
    q = c.queries
    outputs = {
        "scores_today.json": q.scores(date(2026, 12, 6), "Africa/Nairobi"),
        "match_football_live.json": q.match("demo-fb-live-1"),
        "match_tennis_live.json": q.match("demo-tn-live-1"),
        "match_cricket_live.json": q.match("demo-ck-live-1"),
        "match_basketball_break.json": q.match("demo-bb-live-1"),
        "commentary_football.json": q.commentary("demo-fb-live-1"),
        "competition_football.json": q.competition("demo-fb-league"),
        "team_football.json": q.team("demo-fb-nbr"),
        "player_football.json": q.player("demo-fb-nbr-p9"),
        "search_rovers.json": q.search("rovers"),
        "feed_empty.json": q.feed(set(), set(), set()),
        "meta.json": q.meta(),
        "competitions.json": {"competitions": json_safe(demo.competitions())},
    }
    target = Path(out_dir)
    target.mkdir(parents=True, exist_ok=True)
    for name, body in outputs.items():
        (target / name).write_text(json.dumps(body, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {len(outputs)} fixtures to {target}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "fixtures")
