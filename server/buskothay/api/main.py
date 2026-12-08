"""BusKothay API.

Run locally (from the ``server`` folder):

    uvicorn buskothay.api.main:app --reload

Endpoints
---------
GET  /                           web app (installable PWA): live buses, arrivals, ride sharing
GET  /status                     status page for people (refreshes every 5 s)
GET  /ride-model                 ride detection v2 weights, for the web app
GET  /health                     liveness check
GET  /routes                     all routes (with bus company names)
GET  /buses                      every live bus in the city
GET  /network                    every route's line and stops in one download (for ride detection)
GET  /search?q=                  find buses by company, route or stop name (Ramjan, Romjan, রমজান...)
GET  /near?lat=&lon=             buses that pass near a place, with arrival times there
GET  /routes/{route_id}/eta-to?lat=&lon=   where this route's buses are and when they reach a place
GET  /routes/{route_id}          one route: line and stops for both directions
GET  /routes/{route_id}/buses    live buses on a route right now
GET  /stops                      all stops and the routes that serve them
GET  /stops/{stop_id}/eta        arrival estimates at a stop
POST /pings                      position pings (one object or a list), HTTP fallback
GET  /admin                      admin web: live dashboard and route editor
GET  /admin/stats                counters for the data-quality dashboard
PUT/POST/DELETE /admin/routes...  edit route files (needs X-Admin-Token)
POST /labelled-trips             upload a trip recorded with the app's recorder (JSON Lines)
GET  /labelled-trips             list uploaded labelled trips
GET  /labelled-trips/{trip_id}   download one labelled trip
WS   /ws/ingest                  rider phones stream pings; one ack per message
WS   /ws/routes/{route_id}       viewers get a snapshot, then live updates
"""

from __future__ import annotations

import asyncio
import contextlib
import html
import json
import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse

from .. import __version__
from ..config import Params, Settings
from ..demo import DemoSettings, run_demo
from ..eta import SegmentPaceModel
from ..labelled import LabelledTripStore
from ..models import Ping
from ..pipeline import Pipeline
from ..ride_features import DEFAULT_MODEL
from ..routes import RouteNetwork
from ..trips import JsonlTripStore
from .admin import make_admin_router
from .hub import make_hub

log = logging.getLogger("buskothay")

MAX_BATCH = 50
WEB_APP = Path(__file__).resolve().parent / "static" / "app"
WEB_TYPES = {
    ".js": "text/javascript",
    ".webmanifest": "application/manifest+json",
    ".png": "image/png",
    ".html": "text/html",
    ".json": "application/json",
}
SAVE_EVERY_S = 300.0


class AppState:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.network = RouteNetwork.from_geojson_dir(settings.routes_dir)
        self.pace_path = settings.data_dir / "pace_model.json"
        self.store = JsonlTripStore(settings.data_dir / "trips")
        self.pipeline = Pipeline(
            self.network,
            Params(),
            pace_model=SegmentPaceModel.load_or_new(self.pace_path),
            trip_store=self.store,
            tz_offset_h=settings.timezone_offset_h,
        )
        self.hub = make_hub(settings.redis_url)
        self.labelled = LabelledTripStore(settings.data_dir / "labelled")
        self.admin_token = settings.admin_token or secrets.token_urlsafe(9)
        self.started = time.time()
        if not settings.admin_token:
            print(f"BusKothay admin token for this run: {self.admin_token}  (set ADMIN_TOKEN to choose one)", flush=True)

    def reload_routes(self) -> None:
        """Pick up edited route files. Live buses restart; the learned arrival model is kept."""
        network = RouteNetwork.from_geojson_dir(self.settings.routes_dir)
        self.pipeline.trips.finish_all()
        self.network = network
        self.pipeline = Pipeline(
            network,
            Params(),
            pace_model=self.pipeline.pace_model,
            trip_store=self.store,
            tz_offset_h=self.settings.timezone_offset_h,
        )

    def ingest_many(self, payload: object) -> list[dict]:
        items = payload if isinstance(payload, list) else [payload]
        acks = []
        now = time.time()
        for item in items[:MAX_BATCH]:
            try:
                ping = Ping.from_dict(item)
            except ValueError as exc:
                acks.append({"ok": False, "reason": "bad_format", "detail": str(exc)})
                continue
            acks.append(self.pipeline.ingest(ping, now=now).to_ack())
        if len(items) > MAX_BATCH:
            acks.extend({"ok": False, "reason": "batch_too_large"} for _ in items[MAX_BATCH:])
        return acks

    def save(self, now: float) -> None:
        self.pipeline.pace_model.save(self.pace_path)
        self.store.cleanup(self.settings.retention_days, now)


def render_status_page(state: AppState) -> str:
    """A small HTML page so opening the server in a browser shows something useful."""
    now = time.time()
    views = state.pipeline.bus_views(now)
    stats = state.pipeline.stats()
    rows = []
    for route in state.network.routes.values():
        buses = [v for variant in route.variants for v in views.get(variant.key, [])]
        confirmed = sum(1 for b in buses if b.confirmed)
        riders = sum(b.riders for b in buses)
        rid = html.escape(route.id)
        rows.append(
            f"<tr><td><span class='dot' style='background:{html.escape(route.color)}'></span>{rid}</td>"
            f"<td>{html.escape(route.name)}<br><small>{html.escape(route.name_bn)}</small></td>"
            f"<td>{len(buses)}</td><td>{confirmed}</td><td>{riders}</td>"
            f"<td><a href='/routes/{rid}/buses'>buses</a> · <a href='/routes/{rid}'>stops</a></td></tr>"
        )
    counters = stats["counters"]
    dropped = sum(v for k, v in counters.items() if k.startswith("dropped_"))
    uptime_min = (now - state.started) / 60
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta http-equiv="refresh" content="5">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>BusKothay server</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:820px;margin:32px auto;padding:0 16px;color:#1b1b1b}}
h1{{color:#0e7c4a;margin-bottom:4px}} .sub{{color:#666;margin-top:0}}
.cards{{display:flex;gap:12px;flex-wrap:wrap;margin:20px 0}}
.card{{flex:1;min-width:140px;border:1px solid #ddd;border-radius:10px;padding:12px}}
.card b{{display:block;font-size:28px}} table{{width:100%;border-collapse:collapse}}
th,td{{text-align:left;padding:8px;border-bottom:1px solid #eee}} small{{color:#777}}
.dot{{display:inline-block;width:10px;height:10px;border-radius:50%;margin-right:6px}}
a{{color:#0e7c4a}}
@media (prefers-color-scheme:dark){{body{{background:#111;color:#eee}}.card,th,td{{border-color:#333}}}}
</style></head><body>
<h1>BusKothay server is running</h1>
<p class="sub">Updates every 5 seconds · up {uptime_min:.0f} min</p>
<div class="cards">
<div class="card"><b>{stats["buses"]}</b>buses on the map</div>
<div class="card"><b>{stats["active_devices"]}</b>phones sharing</div>
<div class="card"><b>{counters.get("accepted", 0)}</b>pings accepted</div>
<div class="card"><b>{dropped}</b>pings dropped</div>
</div>
<table><tr><th>Route</th><th>Name</th><th>Buses</th><th>Confirmed</th><th>Riders</th><th></th></tr>
{"".join(rows)}</table>
<p>More: <a href="/">web app</a> · <a href="/admin">admin</a> · <a href="/docs">API docs</a> · <a href="/stops">stops</a> · <a href="/admin/stats">stats (JSON)</a></p>
</body></html>"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    state = AppState(settings)

    async def broadcast_loop() -> None:
        last_save = time.time()
        while True:
            await asyncio.sleep(settings.broadcast_interval_s)
            now = time.time()
            try:
                state.pipeline.tick(now)
                views = state.pipeline.bus_views(now)
                for route_id in state.network.routes:
                    if state.hub.has_subscribers(route_id):
                        snap = state.pipeline.route_snapshot(route_id, now, views)
                        await state.hub.publish(route_id, json.dumps(snap))
                if now - last_save >= SAVE_EVERY_S:
                    state.save(now)
                    last_save = now
            except Exception:  # keep broadcasting even if one round fails
                log.exception("broadcast loop error")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        tasks = [asyncio.create_task(broadcast_loop())]
        if settings.demo:
            demo = DemoSettings(
                headway_min=settings.demo_headway_min,
                route_ids=frozenset(settings.demo_routes) or None,
            )
            log.warning("DEMO MODE: simulated buses on %s", ", ".join(settings.demo_routes) or "every route")
            tasks.append(asyncio.create_task(run_demo(lambda: state.pipeline, lambda: state.network, demo)))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
            for task in tasks:
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            state.pipeline.trips.finish_all()
            state.save(time.time())
            await state.hub.close()

    app = FastAPI(title="BusKothay API", version=__version__, lifespan=lifespan)
    app.state.bk = state
    app.include_router(make_admin_router(state))
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.cors_origins),
        allow_methods=["*"],
        allow_headers=["*"],
    )

    def _route_or_404(route_id: str):
        route = state.network.routes.get(route_id)
        if route is None:
            raise HTTPException(status_code=404, detail=f"unknown route: {route_id}")
        return route

    @app.get("/", include_in_schema=False)
    def web_app() -> FileResponse:
        return FileResponse(WEB_APP / "index.html", media_type="text/html")

    @app.get("/sw.js", include_in_schema=False)
    def service_worker() -> FileResponse:
        return FileResponse(
            WEB_APP / "sw.js",
            media_type="text/javascript",
            headers={"Service-Worker-Allowed": "/", "Cache-Control": "no-cache"},
        )

    @app.get("/app/{path:path}", include_in_schema=False)
    def web_app_file(path: str) -> FileResponse:
        target = (WEB_APP / path).resolve()
        if WEB_APP.resolve() not in target.parents or not target.is_file():
            raise HTTPException(status_code=404, detail="not found")
        media = WEB_TYPES.get(target.suffix, "application/octet-stream")
        return FileResponse(target, media_type=media, headers={"Cache-Control": "no-cache"})

    @app.get("/ride-model")
    def ride_model() -> FileResponse:
        if not DEFAULT_MODEL.is_file():
            raise HTTPException(status_code=404, detail="no ride model on this server")
        return FileResponse(DEFAULT_MODEL, media_type="application/json")

    @app.get("/status", response_class=HTMLResponse, include_in_schema=False)
    def status_page() -> str:
        return render_status_page(state)

    @app.get("/health")
    def health() -> dict:
        return {
            "status": "ok",
            "version": __version__,
            "uptime_s": round(time.time() - state.started),
            "demo": settings.demo,  # true: the buses on the map are simulated
        }

    @app.get("/routes")
    def list_routes() -> list[dict]:
        return [r.to_summary() for r in state.network.routes.values()]

    @app.get("/network")
    def network() -> dict:
        """All route lines and stops, compact: [lat, lon] pairs rounded to ~1 m."""
        out = []
        for r in state.network.routes.values():
            out.append(
                {
                    "id": r.id,
                    "line": [[round(lat, 5), round(lon, 5)] for lat, lon in r.coords_latlon],
                    "stops": [[round(s.lat, 5), round(s.lon, 5)] for s in r.stops],
                }
            )
        return {"routes": out}

    @app.get("/search")
    def search(q: str = Query(..., min_length=1, max_length=60), limit: int = Query(30, ge=1, le=100)) -> dict:
        views = state.pipeline.bus_views()
        routes = []
        for route, why in state.network.search(q, limit):
            item = route.to_summary()
            item["matched"] = why
            item["live_buses"] = sum(len(views.get(v.key, [])) for v in route.variants)
            routes.append(item)
        return {"query": q, "routes": routes}

    @app.get("/near")
    def near(
        lat: float = Query(..., ge=-90, le=90),
        lon: float = Query(..., ge=-180, le=180),
        radius_m: float = Query(500, ge=50, le=3000),
        limit: int = Query(30, ge=1, le=100),
    ) -> dict:
        found = state.network.routes_near(lat, lon, radius_m)[:limit]
        items = state.pipeline.etas_to_point(lat, lon, [(r.id, d) for r, d in found])
        # Routes with a bus on its way first, soonest first; then the rest by walking distance.
        items.sort(key=lambda it: (it["next_eta_s"] is None, it["next_eta_s"] or 0, it["walk_m"]))
        return {"lat": lat, "lon": lon, "radius_m": radius_m, "routes": items}

    @app.get("/routes/{route_id}/eta-to")
    def eta_to(
        route_id: str,
        lat: float = Query(..., ge=-90, le=90),
        lon: float = Query(..., ge=-180, le=180),
    ) -> dict:
        route = _route_or_404(route_id)
        x, y = state.network.proj.to_xy(lat, lon)
        walk = route.variants[0].project(x, y).offset
        return state.pipeline.etas_to_point(lat, lon, [(route_id, walk)], max_buses=5)[0]

    @app.get("/routes/{route_id}")
    def get_route(route_id: str) -> dict:
        return _route_or_404(route_id).to_detail()

    @app.get("/routes/{route_id}/stops")
    def get_route_stops(route_id: str, direction: int = Query(0, ge=0, le=1)) -> list[dict]:
        return _route_or_404(route_id).to_detail()["stops"][str(direction)]

    @app.get("/buses")
    def all_buses() -> dict:
        """Every live bus in the city, for the whole-city map."""
        views = state.pipeline.bus_views()
        buses = [v.to_public() for vs in views.values() for v in vs]
        return {"count": len(buses), "buses": buses}

    @app.get("/routes/{route_id}/buses")
    def get_route_buses(route_id: str) -> dict:
        _route_or_404(route_id)
        return state.pipeline.route_snapshot(route_id)

    @app.get("/stops")
    def list_stops() -> list[dict]:
        out = []
        for stop in state.network.stops.values():
            serving = state.network.variants_serving(stop.id)
            out.append(
                {
                    "id": stop.id,
                    "name": stop.name,
                    "name_bn": stop.name_bn,
                    "lat": stop.lat,
                    "lon": stop.lon,
                    "routes": sorted({v.route_id for v, _ in serving}),
                }
            )
        return out

    @app.get("/stops/{stop_id}/eta")
    def stop_eta(stop_id: str) -> dict:
        stop = state.network.stops.get(stop_id)
        if stop is None:
            raise HTTPException(status_code=404, detail=f"unknown stop: {stop_id}")
        return {
            "stop": {"id": stop.id, "name": stop.name, "name_bn": stop.name_bn},
            "arrivals": state.pipeline.stop_etas(stop_id),
        }

    @app.post("/pings")
    async def post_pings(request: Request) -> list[dict]:
        try:
            payload = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise HTTPException(status_code=400, detail="body must be JSON") from exc
        return state.ingest_many(payload)

    @app.get("/admin/stats")
    def admin_stats() -> dict:
        return state.pipeline.stats()

    @app.post("/labelled-trips")
    async def upload_labelled_trip(request: Request) -> dict:
        body = await request.body()
        try:
            trip = state.labelled.save(body.decode("utf-8"))
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=400, detail="file must be UTF-8 text") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"ok": True, **trip.summary()}

    @app.get("/labelled-trips")
    def list_labelled_trips() -> list[dict]:
        return state.labelled.list()

    @app.get("/labelled-trips/{trip_id}")
    def get_labelled_trip(trip_id: str) -> FileResponse:
        path = state.labelled.path(trip_id)
        if path is None:
            raise HTTPException(status_code=404, detail=f"unknown labelled trip: {trip_id}")
        return FileResponse(path, media_type="application/x-ndjson", filename=path.name)

    @app.websocket("/ws/ingest")
    async def ws_ingest(ws: WebSocket) -> None:
        await ws.accept()
        try:
            while True:
                text = await ws.receive_text()
                try:
                    payload = json.loads(text)
                except json.JSONDecodeError:
                    await ws.send_json({"ok": False, "reason": "bad_json"})
                    continue
                acks = state.ingest_many(payload)
                await ws.send_json(acks if isinstance(payload, list) else acks[0])
        except WebSocketDisconnect:
            return

    @app.websocket("/ws/routes/{route_id}")
    async def ws_route(ws: WebSocket, route_id: str) -> None:
        if route_id not in state.network.routes:
            await ws.close(code=4404)
            return
        await ws.accept()
        try:
            await ws.send_json(state.pipeline.route_snapshot(route_id))
            async with state.hub.subscribe(route_id) as messages:
                async for payload in messages:
                    await ws.send_text(payload)
        except WebSocketDisconnect:
            return
        except Exception as exc:  # the viewer went away mid-send; nothing to clean up
            log.debug("viewer of route %s disconnected: %r", route_id, exc)

    return app


app = create_app()
