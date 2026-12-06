"""FastAPI application. Run with ``uvicorn app.api:app --reload``."""

from __future__ import annotations

import hashlib
import hmac
import logging
from contextlib import asynccontextmanager
from datetime import date

from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse

from .config import load_settings
from .container import Container, build_container
from .domain.models import Sport
from .domain.timeutil import InvalidTimezone, today_in
from .providers.base import NotSupported, ProviderError
from .services.gateway import Unavailable
from .services.queries import BadRequest, NotFound

log = logging.getLogger("statsmatchfocus")


def _csv(value: str | None) -> set[str]:
    return {v.strip() for v in (value or "").split(",") if v.strip()}


def _sports(value: str | None) -> set[Sport]:
    try:
        return {Sport(v) for v in _csv(value)}
    except ValueError as exc:
        raise HTTPException(400, f"Unknown sport: {exc}") from exc


def create_app(container: Container | None = None) -> FastAPI:
    holder: dict[str, Container] = {}

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        c = container or build_container(load_settings())
        holder["c"] = c
        app.state.container = c
        if c.settings.poller_enabled:
            c.refresher.start()
        log.info("StatsMatchFocus backend started in %s mode with provider %s",
                 c.settings.app_mode, c.provider.name)
        yield
        c.refresher.stop()

    app = FastAPI(title="StatsMatchFocus API", version="1.0.0", lifespan=lifespan)

    def c() -> Container:
        return holder["c"]

    @app.middleware("http")
    async def mode_header(request: Request, call_next):
        response: Response = await call_next(request)
        if "c" in holder:
            response.headers["X-SMF-Mode"] = holder["c"].settings.app_mode
        return response

    @app.exception_handler(NotFound)
    async def _not_found(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=404)

    @app.exception_handler(BadRequest)
    async def _bad(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(InvalidTimezone)
    async def _tz(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.exception_handler(Unavailable)
    async def _unavailable(_, exc):
        return JSONResponse({"detail": str(exc)}, status_code=503)

    @app.exception_handler(ProviderError)
    async def _provider(_, exc):
        return JSONResponse({"detail": f"Data provider error: {exc}"}, status_code=502)

    # ---- health & meta ----------------------------------------------------

    @app.get("/health")
    def health():
        r = c().refresher
        return {"status": "ok", "mode": c().settings.app_mode, "provider": c().provider.name,
                "poller_last_tick": r.last_tick.isoformat() if r.last_tick else None,
                "poller_last_error": r.last_error, "upstream_calls": c().gateway.upstream_calls}

    @app.get("/v1/meta")
    def meta():
        return c().queries.meta()

    # ---- scores & matches -------------------------------------------------

    @app.get("/v1/scores")
    def scores(day: date | None = Query(None, alias="date"), tz: str = "UTC", live: bool = False,
               sports: str | None = None, teams: str | None = None, competitions: str | None = None):
        d = day or today_in(tz, c().clock())
        return c().queries.scores(d, tz, live, _sports(sports) or None, _csv(teams), _csv(competitions))

    @app.get("/v1/matches/{match_id}")
    def match(match_id: str):
        return c().queries.match(match_id)

    @app.get("/v1/matches/{match_id}/commentary")
    def commentary(match_id: str):
        return c().queries.commentary(match_id)

    # ---- competitions, teams, players, search ---------------------------

    @app.get("/v1/competitions")
    def competitions():
        from .domain.models import json_safe

        return {"competitions": json_safe(c().provider.competitions())}

    @app.get("/v1/competitions/{competition_id}")
    def competition(competition_id: str):
        return c().queries.competition(competition_id)

    @app.get("/v1/teams/{team_id}")
    def team(team_id: str):
        return c().queries.team(team_id)

    @app.get("/v1/players/{player_id}")
    def player(player_id: str):
        return c().queries.player(player_id)

    @app.get("/v1/search")
    def search(q: str = Query("", max_length=60)):
        return c().queries.search(q)

    @app.get("/v1/feed")
    def feed(teams: str | None = None, competitions: str | None = None, sports: str | None = None):
        return c().queries.feed(_csv(teams), _csv(competitions), _sports(sports))

    # ---- devices (anonymous, no account) ------------------------------------

    @app.put("/v1/devices/{install_id}")
    async def put_device(install_id: str, request: Request):
        body = await request.json()
        return c().queries.put_device(install_id, body)

    @app.delete("/v1/devices/{install_id}", status_code=204)
    def delete_device(install_id: str):
        c().queries.delete_device(install_id)
        return Response(status_code=204)

    # ---- provider webhooks ----------------------------------------------------

    @app.post("/v1/webhooks/{provider}")
    async def webhook(provider: str, request: Request):
        cont = c()
        if provider != cont.provider.name:
            raise HTTPException(404, "Unknown provider")
        body = await request.body()
        secret = cont.settings.webhook_secret
        if secret:
            sent = request.headers.get("X-SMF-Signature", "")
            expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
            if not hmac.compare_digest(sent, expected):
                raise HTTPException(401, "Bad signature")
        elif not cont.settings.is_demo:
            raise HTTPException(503, "WEBHOOK_SECRET is not configured")
        try:
            snapshots = cont.provider.parse_webhook(dict(request.headers), body)
        except NotSupported as exc:
            raise HTTPException(501, str(exc)) from exc
        reports = [cont.pipeline.ingest(s) for s in snapshots]
        return {"ingested": len(reports), "reports": [r.__dict__ for r in reports]}

    # ---- demo controls ----------------------------------------------------------

    def _demo():
        cont = c()
        if not (cont.settings.demo_controls_enabled and cont.provider.is_demo):
            raise HTTPException(404, "Demo controls are disabled")
        return cont

    @app.get("/v1/demo/scripts")
    def demo_scripts():
        cont = _demo()
        return {"scripted_matches": cont.provider.scripted_matches()}

    @app.post("/v1/demo/matches/{match_id}/advance")
    def demo_advance(match_id: str):
        cont = _demo()
        try:
            step = cont.provider.advance(match_id)
        except NotSupported as exc:
            raise HTTPException(404, str(exc)) from exc
        report = cont.pipeline.ingest(cont.provider.match_snapshot(match_id))
        return {**step, "ingest": report.__dict__}

    @app.post("/v1/demo/reset")
    def demo_reset():
        cont = _demo()
        cont.provider.reset()
        cont.store.reset_demo_matches()
        cont.gateway.clear()
        cont.refresher.tick()  # seed live matches so the next advance alerts
        return {"reset": True}

    @app.post("/v1/demo/push-test/{install_id}")
    def demo_push_test(install_id: str):
        cont = _demo()
        device = cont.store.get_device(install_id)
        if device is None or not device.fcm_token:
            raise HTTPException(404, "Device not registered or has no FCM token")
        from .services.push import PushMessage

        result = cont.sender.send(device.fcm_token, PushMessage(data={
            "type": "match_alert", "kind": "test", "match_id": "demo-fb-live-1", "sport": "football",
            "title": "Test alert (demo)", "body": "If you can read this, push delivery works.",
            "dedup_key": f"test:{cont.clock().timestamp()}", "tag": "test",
            "deep_link": "statsmatchfocus://match/demo-fb-live-1", "demo": "true"}))
        return {"ok": result.ok, "error": result.error}

    return app


app = create_app()
