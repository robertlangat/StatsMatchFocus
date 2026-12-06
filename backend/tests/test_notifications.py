"""The demo script driven through the real ingest -> alert -> push pipeline."""

from app.domain.match_state import Snapshot
from app.domain.models import MatchStatus
from app.services.notifications import NotificationDispatcher
from app.services.pipeline import MatchPipeline
from app.store.base import DEFAULT_ALERTS, Device, Follow

FB = "demo-fb-live-1"
AF = "demo-af-live-1"


def register(container, install_id, follows, muted=(), enabled=True, token=None):
    container.store.upsert_device(Device(install_id, token or f"token-{install_id}", alerts_enabled=enabled,
                                         follows=follows, muted_match_ids=set(muted)))


def sent_to(container, install_id):
    return [m.data for t, m in container.sender.sent if t == f"token-{install_id}"]


def step(container, match_id):
    container.provider.advance(match_id)
    return container.pipeline.ingest(container.provider.match_snapshot(match_id))


def seed(container):
    container.refresher.tick()  # first sight of each live match: stored, no alerts


def test_first_sight_of_a_live_match_sends_nothing(container):
    register(container, "fan", [Follow("team", "demo-fb-nbr")])
    reports = container.refresher.tick()
    assert reports and all(r.first_seen for r in reports)
    assert container.sender.sent == []


def test_full_football_script_alerts_once_and_corrects_var(container):
    register(container, "fan", [Follow("team", "demo-fb-nbr")])
    seed(container)

    step(container, FB)  # 41' NBR goal 1-1
    msgs = sent_to(container, "fan")
    assert len(msgs) == 1 and msgs[0]["kind"] == "goal"
    assert "1–1" in msgs[0]["body"]
    assert msgs[0]["deep_link"] == f"statsmatchfocus://match/{FB}"

    r = step(container, FB)  # provider re-sends with a duplicated event
    assert r.duplicates_ignored >= 1
    assert len(sent_to(container, "fan")) == 1

    step(container, FB)  # half-time: no alert kind for breaks
    step(container, FB)  # 58' PWC goal 2-1
    goal_msg = sent_to(container, "fan")[-1]
    assert goal_msg["kind"] == "goal" and "2–1" in goal_msg["body"]

    r = step(container, FB)  # VAR rules it out
    assert r.score_corrected
    correction = sent_to(container, "fan")[-1]
    assert correction["title"] == "Goal ruled out"
    assert correction["corrects_key"] == goal_msg["dedup_key"]
    assert correction["tag"] == goal_msg["tag"]  # replaces the wrong notification on the phone
    assert "1–1" in correction["body"]

    step(container, FB)  # red card
    assert sent_to(container, "fan")[-1]["kind"] == "red_card"
    step(container, FB)  # 77' winner
    step(container, FB)  # full time
    final = sent_to(container, "fan")[-1]
    assert final["kind"] == "final_score" and "2–1" in final["body"]

    kinds = [m["kind"] for m in sent_to(container, "fan")]
    assert kinds == ["goal", "goal", "goal", "red_card", "goal", "final_score"]
    keys = [m["dedup_key"] for m in sent_to(container, "fan")]
    assert len(keys) == len(set(keys))

    # Timeline keeps the overturned goal, flagged.
    _, events = container.store.get_match_state(FB)
    assert [e.id for e in events if e.retracted] == [f"{FB}-e12"]


def test_retries_and_a_second_worker_cannot_double_send(container):
    register(container, "fan", [Follow("match", FB)])
    seed(container)
    container.provider.advance(FB)
    snap = container.provider.match_snapshot(FB)
    container.pipeline.ingest(snap)
    container.pipeline.ingest(snap)  # webhook retry
    # A second pipeline instance sharing the store (e.g. another worker).
    other = MatchPipeline(container.gateway, container.store,
                          NotificationDispatcher(container.store, container.sender), container.queries.names)
    other.ingest(snap)
    assert len(sent_to(container, "fan")) == 1


def test_muted_disabled_and_unrelated_devices_get_nothing(container):
    register(container, "muted", [Follow("team", "demo-fb-pwc")], muted=[FB])
    register(container, "off", [Follow("team", "demo-fb-pwc")], enabled=False)
    register(container, "other", [Follow("team", "demo-fb-kiu")])
    register(container, "cards-only", [Follow("competition", "demo-fb-league", ("red_card",))])
    seed(container)
    for _ in range(8):
        step(container, FB)
    assert sent_to(container, "muted") == []
    assert sent_to(container, "off") == []
    assert sent_to(container, "other") == []
    assert [m["kind"] for m in sent_to(container, "cards-only")] == ["red_card"]


def test_correction_only_goes_to_devices_that_saw_the_original(container):
    seed(container)
    for _ in range(4):  # through the 58' goal
        step(container, FB)
    register(container, "late", [Follow("match", FB)])  # follows after the goal alert
    step(container, FB)  # VAR retraction
    assert sent_to(container, "late") == []


def test_touchdown_overturned_on_review(container):
    register(container, "nfl", [Follow("team", "demo-af-tbl", DEFAULT_ALERTS)])
    seed(container)
    step(container, AF)  # TD 24-14
    td = sent_to(container, "nfl")[-1]
    assert td["kind"] == "touchdown" and "24–14" in td["body"]
    r = step(container, AF)  # overturned (explicit retraction)
    assert r.score_corrected
    fix = sent_to(container, "nfl")[-1]
    assert fix["title"] == "Touchdown overturned" and "17–14" in fix["body"]
    step(container, AF)  # FG: other_score is off by default
    assert sent_to(container, "nfl")[-1] is fix
    step(container, AF)  # away TD
    step(container, AF)  # final
    assert sent_to(container, "nfl")[-1]["kind"] == "final_score"


def test_match_start_and_postponement_alerts(container):
    register(container, "fan", [Follow("team", "demo-fb-kiu")])
    snap = container.provider.match_snapshot("demo-fb-t1")
    container.pipeline.ingest(snap)  # seen while scheduled
    m = snap.match
    m.status, m.clock = MatchStatus.LIVE, "1'"
    container.pipeline.ingest(Snapshot(m, [], complete=True))
    assert sent_to(container, "fan")[-1]["kind"] == "match_start"
    m.status, m.status_detail = MatchStatus.SUSPENDED, "Suspended – floodlight failure"
    container.pipeline.ingest(Snapshot(m, [], complete=True))
    assert sent_to(container, "fan")[-1]["kind"] == "status_change"
    assert "floodlight" in sent_to(container, "fan")[-1]["body"]


def test_invalid_token_is_cleared(container):
    class Rejecting:
        sent = []

        def send(self, token, message):
            from app.services.push import SendResult

            return SendResult(ok=False, invalid_token=True, error="UNREGISTERED")

    container.dispatcher.sender = Rejecting()
    register(container, "gone", [Follow("match", FB)])
    seed(container)
    step(container, FB)
    assert container.store.get_device("gone").fcm_token is None
