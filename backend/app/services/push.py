"""Push delivery. ``FcmSender`` uses the FCM HTTP v1 API with a service
account; ``LoggingPushSender`` is used in demo mode and tests."""

from __future__ import annotations

import json
import logging
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable, Protocol

log = logging.getLogger(__name__)

FCM_SCOPE = "https://www.googleapis.com/auth/firebase.messaging"


@dataclass(frozen=True)
class PushMessage:
    # Data-only messages: the app builds the notification itself, so it can
    # dedupe, replace corrected alerts and open the right match.
    data: dict[str, str]
    ttl_seconds: int = 3600


@dataclass(frozen=True)
class SendResult:
    ok: bool
    invalid_token: bool = False
    error: str | None = None


class PushSender(Protocol):
    def send(self, token: str, message: PushMessage) -> SendResult: ...


class LoggingPushSender:
    def __init__(self) -> None:
        self.sent: list[tuple[str, PushMessage]] = []
        self._lock = threading.Lock()

    def send(self, token: str, message: PushMessage) -> SendResult:
        with self._lock:
            self.sent.append((token, message))
        log.info("[push:demo] %s -> %s: %s", token[:12], message.data.get("title"), message.data.get("body"))
        return SendResult(ok=True)


class FcmSender:
    """FCM HTTP v1 sender authenticated with a Google service account."""

    def __init__(self, project_id: str, service_account_file: str,
                 http_post: Callable[..., Any] | None = None,
                 sleep: Callable[[float], None] = time.sleep, max_attempts: int = 3):
        with open(service_account_file, encoding="utf-8") as fh:
            self._account = json.load(fh)
        self.project_id = project_id
        self._post = http_post or self._requests_post
        self._sleep = sleep
        self._max_attempts = max_attempts
        self._token: str | None = None
        self._token_expiry = 0.0
        self._lock = threading.Lock()

    @staticmethod
    def _requests_post(url, **kwargs):
        import requests

        return requests.post(url, timeout=10, **kwargs)

    def build_assertion(self, now: float | None = None) -> str:
        import jwt  # PyJWT

        issued = int(now if now is not None else time.time())
        claims = {
            "iss": self._account["client_email"],
            "scope": FCM_SCOPE,
            "aud": self._account.get("token_uri", "https://oauth2.googleapis.com/token"),
            "iat": issued,
            "exp": issued + 3600,
        }
        return jwt.encode(claims, self._account["private_key"], algorithm="RS256",
                          headers={"kid": self._account.get("private_key_id")})

    def _access_token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._token_expiry - 60:
                return self._token
            resp = self._post(
                self._account.get("token_uri", "https://oauth2.googleapis.com/token"),
                data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                      "assertion": self.build_assertion()})
            if resp.status_code != 200:
                raise RuntimeError(f"OAuth token request failed: {resp.status_code}")
            body = resp.json()
            self._token = body["access_token"]
            self._token_expiry = time.time() + int(body.get("expires_in", 3600))
            return self._token

    def send(self, token: str, message: PushMessage) -> SendResult:
        url = f"https://fcm.googleapis.com/v1/projects/{self.project_id}/messages:send"
        payload = {"message": {"token": token, "data": message.data,
                               "android": {"priority": "high", "ttl": f"{message.ttl_seconds}s"}}}
        error = "unknown"
        for attempt in range(1, self._max_attempts + 1):
            try:
                resp = self._post(url, json=payload,
                                  headers={"Authorization": f"Bearer {self._access_token()}"})
            except Exception as exc:  # network failure: retry
                error = str(exc)
            else:
                if resp.status_code == 200:
                    return SendResult(ok=True)
                text = getattr(resp, "text", "")
                if resp.status_code == 404 or "UNREGISTERED" in text or (
                        resp.status_code == 400 and "registration token" in text.lower()):
                    return SendResult(ok=False, invalid_token=True, error=text[:200])
                if resp.status_code not in (429, 500, 502, 503, 504):
                    return SendResult(ok=False, error=f"{resp.status_code}: {text[:200]}")
                error = f"{resp.status_code}"
                retry_after = resp.headers.get("Retry-After") if hasattr(resp, "headers") else None
                if retry_after and retry_after.isdigit():
                    self._sleep(min(float(retry_after), 30))
                    continue
            self._sleep(min(2 ** attempt, 10))
        return SendResult(ok=False, error=error)
