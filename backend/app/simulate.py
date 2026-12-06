"""Run the demo event scripts end to end in the terminal.

    python -m app.simulate            # football script (goal, retry, VAR, red, final)
    python -m app.simulate --gridiron # touchdown overturned on review

Uses the same reconcile -> alert -> dedupe pipeline as the server, with a
pretend device following both teams. No network, database or Firebase needed.
"""

from __future__ import annotations

import argparse

from .config import Settings
from .container import build_container
from .providers.demo import DemoProvider
from .services.news import NewsService
from .services.push import LoggingPushSender
from .store.base import ALERT_KINDS, Device, Follow
from .store.memory import MemoryStore


def run(match_id: str) -> int:
    settings = Settings(app_mode="demo", provider="demo", poller_enabled=False)
    sender = LoggingPushSender()
    c = build_container(settings, store=MemoryStore(), sender=sender, news=NewsService([]))
    c.store.upsert_device(Device("simulated-phone", "simulated-token", alerts_enabled=True,
                                 follows=[Follow("match", match_id, ALERT_KINDS)]))
    demo = c.provider
    assert isinstance(demo, DemoProvider)
    c.refresher.tick()
    print(f"[demo] {match_id}: seeded live state, following with every alert kind\n")
    done, shown = False, 0
    while not done:
        step = demo.advance(match_id)
        report = c.pipeline.ingest(demo.match_snapshot(match_id))
        match, events = c.store.get_match_state(match_id)
        assert match is not None
        print(f"step {step['step']}/{step['total']}: {step['description']}")
        print(f"  score {match.score.home}-{match.score.away}  status={match.status.value}  clock={match.clock}"
              f"  changes={report.changes} duplicates_ignored={report.duplicates_ignored}"
              f"  score_corrected={report.score_corrected}")
        for _, msg in sender.sent[shown:]:
            extra = f"  (replaces {msg.data['corrects_key']})" if "corrects_key" in msg.data else ""
            print(f"  PUSH  {msg.data['title']} | {msg.data['body']}{extra}")
        if len(sender.sent) == shown:
            print("  (no push)")
        shown = len(sender.sent)
        done = step["done"]
    retracted = [e for e in events if e.retracted]
    print(f"\n{shown} pushes sent; {len(retracted)} event(s) kept in the timeline as cancelled.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--gridiron", action="store_true", help="run the American football script")
    args = parser.parse_args()
    return run("demo-af-live-1" if args.gridiron else "demo-fb-live-1")


if __name__ == "__main__":
    raise SystemExit(main())
