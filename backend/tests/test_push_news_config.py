import json
from datetime import datetime

import pytest

from app.config import ConfigError, Settings
from app.domain.models import Match, MatchStatus, Score, Sport
from app.domain.timeutil import UTC
from app.services.news import NewsService, parse_feed
from app.services.push import FcmSender, PushMessage
from app.store.base import DemoDataRejected
from app.store.memory import MemoryStore


@pytest.fixture
def service_account(tmp_path):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    path = tmp_path / "sa.json"
    path.write_text(json.dumps({"client_email": "push@example.iam.gserviceaccount.com", "private_key": pem,
                                "private_key_id": "k1", "token_uri": "https://oauth2.googleapis.com/token"}))
    return path, key.public_key()


class Resp:
    def __init__(self, status, body=None, text="", headers=None):
        self.status_code, self._body, self.text, self.headers = status, body or {}, text, headers or {}

    def json(self):
        return self._body


def test_fcm_assertion_is_a_valid_service_account_jwt(service_account):
    import jwt

    path, public = service_account
    sender = FcmSender("proj", str(path), http_post=lambda *a, **k: None)
    claims = jwt.decode(sender.build_assertion(now=1_800_000_000), public, algorithms=["RS256"],
                        audience="https://oauth2.googleapis.com/token",
                        options={"verify_exp": False, "verify_iat": False})
    assert claims["scope"] == "https://www.googleapis.com/auth/firebase.messaging"
    assert claims["exp"] - claims["iat"] == 3600


def test_fcm_send_retries_transient_errors_and_flags_dead_tokens(service_account):
    path, _ = service_account
    responses = iter([Resp(200, {"access_token": "at", "expires_in": 3600}),
                      Resp(503), Resp(200, {"name": "ok"}),
                      Resp(404, text='{"error": {"status": "NOT_FOUND", "details": ["UNREGISTERED"]}}')])
    posted = []

    def post(url, **kw):
        posted.append((url, kw))
        return next(responses)

    sender = FcmSender("proj", str(path), http_post=post, sleep=lambda s: None)
    msg = PushMessage({"title": "Goal", "match_id": "m1"})
    assert sender.send("tok", msg).ok
    body = posted[1][1]["json"]["message"]
    assert body["android"]["priority"] == "high" and "notification" not in body  # data-only
    dead = sender.send("tok", msg)
    assert not dead.ok and dead.invalid_token


def test_rss_parsing_keeps_attribution_and_trims_text():
    rss = b"""<rss><channel>
      <item><title>Preview: Home v Away</title><link>https://news.example.org/a</link>
        <pubDate>Sun, 06 Dec 2026 09:00:00 GMT</pubDate><description><![CDATA[<p>Short <b>preview</b></p>]]></description></item>
      <item><title>No date</title><link>https://news.example.org/b</link></item>
    </channel></rss>"""
    items = parse_feed(rss, {"name": "Example News", "sport": "football", "kind": "preview"})
    assert len(items) == 1
    item = items[0]
    assert item.source_name == "Example News" and item.url == "https://news.example.org/a"
    assert item.published_at == datetime(2026, 12, 6, 9, 0, tzinfo=UTC)
    assert item.summary == "Short preview"


def test_news_feeds_without_recorded_permission_are_ignored():
    svc = NewsService([{"name": "A", "url": "u1"}, {"name": "B", "url": "u2", "permission": "Licence 7"}],
                      fetch=lambda url: b"<rss><channel/></rss>")
    assert [f["name"] for f in svc.feeds] == ["B"]


def test_production_config_guards():
    with pytest.raises(ConfigError):
        Settings(app_mode="production", provider="demo", database_url="postgresql://x").validate()
    with pytest.raises(ConfigError):
        Settings(app_mode="production", provider="api_sports", api_sports_key="k",
                 demo_controls_enabled=False).validate()  # no database
    with pytest.raises(ConfigError):
        Settings(app_mode="production", provider="api_sports", api_sports_key="k",
                 database_url="postgresql://x", demo_controls_enabled=True).validate()
    Settings(app_mode="production", provider="api_sports", api_sports_key="k",
             database_url="postgresql://x", demo_controls_enabled=False).validate()


def test_demo_records_cannot_reach_a_production_store():
    store = MemoryStore(allow_demo=False)
    m = Match("demo-x", Sport.FOOTBALL, "c", "h", "a", datetime(2026, 12, 6, tzinfo=UTC),
              MatchStatus.SCHEDULED, Score(None, None), is_demo=True)
    with pytest.raises(DemoDataRejected):
        store.save_match_state(m, [])


def test_dotenv_loader(tmp_path, monkeypatch):
    from app.config import load_settings

    env = tmp_path / ".env"
    env.write_text("APP_MODE=demo\nPOLL_INTERVAL_SECONDS=20\n# comment\nNEWS_FEEDS=\n")
    monkeypatch.delenv("POLL_INTERVAL_SECONDS", raising=False)
    monkeypatch.delenv("APP_MODE", raising=False)
    settings = load_settings(env)
    assert settings.poll_interval_seconds == 20 and settings.is_demo
