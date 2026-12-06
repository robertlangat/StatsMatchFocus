"""HTTP-level tests. Skipped automatically when FastAPI is not installed."""

import hashlib
import hmac
import json

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from app.api import create_app  # noqa: E402


@pytest.fixture
def client(container):
    with TestClient(create_app(container)) as c:
        yield c


def test_health_and_meta(client):
    assert client.get("/health").json()["mode"] == "demo"
    meta = client.get("/v1/meta").json()
    assert {s["sport"] for s in meta["sports"]} >= {"football", "tennis", "cricket"}
    assert client.get("/v1/meta").headers["X-SMF-Mode"] == "demo"


def test_scores_date_tz_and_live_filter(client):
    body = client.get("/v1/scores", params={"date": "2026-12-06", "tz": "Africa/Nairobi", "live": "true"}).json()
    assert body["live_count"] == 7 and body["groups"]
    assert client.get("/v1/scores", params={"tz": "Nowhere/Land"}).status_code == 400
    assert client.get("/v1/scores", params={"sports": "curling"}).status_code == 400


def test_match_commentary_competition_team_search_feed(client):
    assert client.get("/v1/matches/demo-fb-live-1").json()["lineups"]
    assert client.get("/v1/matches/demo-fb-live-1/commentary").json()["entries"]
    assert client.get("/v1/competitions/demo-fb-league").json()["standings"]
    assert client.get("/v1/teams/demo-fb-nbr").json()["squad"]
    assert client.get("/v1/search", params={"q": "lynx"}).json()["teams"]
    assert client.get("/v1/feed").json()["items"]
    assert client.get("/v1/competitions/nope").status_code == 404


def test_device_and_demo_advance_flow(client, container):
    r = client.put("/v1/devices/install-1", json={"fcm_token": "tok", "alerts_enabled": True,
                                                  "follows": [{"kind": "match", "id": "demo-fb-live-1",
                                                               "alerts": ["goal"]}]})
    assert r.status_code == 200
    client.post("/v1/demo/reset")
    step = client.post("/v1/demo/matches/demo-fb-live-1/advance").json()
    assert step["step"] == 1 and step["ingest"]["pushes_sent"] == 1


def test_webhook_signature(client, container):
    object.__setattr__(container.settings, "webhook_secret", "s3cret")
    body = json.dumps({"match_ids": ["demo-fb-live-1"]}).encode()
    assert client.post("/v1/webhooks/demo", content=body).status_code == 401
    sig = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    ok = client.post("/v1/webhooks/demo", content=body, headers={"X-SMF-Signature": sig})
    assert ok.status_code == 200 and ok.json()["ingested"] == 1
