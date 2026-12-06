"""Admin web: live dashboard and route editor at /admin.

Changes to routes need the admin token, sent as the X-Admin-Token header.
Set ADMIN_TOKEN in the environment; if it is not set, the server makes up a
random token at start-up and prints it in the terminal.
"""

from __future__ import annotations

import hmac
import json
from pathlib import Path
from typing import TYPE_CHECKING

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import FileResponse

from ..labelled import parse_trip
from ..route_draft import draft_from_trip
from ..route_files import RouteFiles

if TYPE_CHECKING:
    from .main import AppState

STATIC = Path(__file__).resolve().parent / "static"


def make_admin_router(state: "AppState") -> APIRouter:
    router = APIRouter()
    files = RouteFiles(state.settings.routes_dir)

    def require_token(token: str | None) -> None:
        if not token or not hmac.compare_digest(token, state.admin_token):
            raise HTTPException(status_code=401, detail="admin token missing or wrong (header X-Admin-Token)")

    async def json_body(request: Request) -> dict:
        try:
            data = await request.json()
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            raise HTTPException(status_code=400, detail="body must be JSON") from exc
        if not isinstance(data, dict):
            raise HTTPException(status_code=400, detail="body must be a GeoJSON FeatureCollection")
        return data

    @router.get("/admin", include_in_schema=False)
    def admin_page() -> FileResponse:
        return FileResponse(STATIC / "admin.html", media_type="text/html")

    @router.get("/admin/admin.js", include_in_schema=False)
    def admin_js() -> FileResponse:
        return FileResponse(STATIC / "admin.js", media_type="text/javascript")

    @router.post("/admin/login")
    def admin_login(x_admin_token: str | None = Header(default=None)) -> dict:
        require_token(x_admin_token)
        return {"ok": True}

    @router.get("/admin/labelled-trips/{trip_id}/route-draft")
    def route_draft(trip_id: str, route_id: str | None = None, operator: str | None = None) -> dict:
        """A new route drawn from a recorded bus ride, for the editor (not saved)."""
        path = state.labelled.path(trip_id)
        if path is None:
            raise HTTPException(status_code=404, detail=f"unknown labelled trip: {trip_id}")
        try:
            trip = parse_trip(path.read_text(encoding="utf-8"), name=trip_id)
            return draft_from_trip(trip, route_id=route_id, operator=operator)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/admin/routes/{route_id}/geojson")
    def route_geojson(route_id: str) -> dict:
        data = files.read(route_id)
        if data is None:
            raise HTTPException(status_code=404, detail=f"unknown route: {route_id}")
        return data

    @router.put("/admin/routes/{route_id}")
    async def save_route(route_id: str, request: Request, x_admin_token: str | None = Header(default=None)) -> dict:
        require_token(x_admin_token)
        data = await json_body(request)
        try:
            route = files.save(data, replacing=route_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown route: {route_id}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.reload_routes()
        return {"ok": True, "id": route.id, "stops": len(route.stops)}

    @router.post("/admin/routes")
    async def create_route(request: Request, x_admin_token: str | None = Header(default=None)) -> dict:
        require_token(x_admin_token)
        data = await json_body(request)
        try:
            route = files.save(data, replacing=None)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.reload_routes()
        return {"ok": True, "id": route.id, "stops": len(route.stops)}

    @router.delete("/admin/routes/{route_id}")
    def delete_route(route_id: str, x_admin_token: str | None = Header(default=None)) -> dict:
        require_token(x_admin_token)
        try:
            files.delete(route_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=f"unknown route: {route_id}") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        state.reload_routes()
        return {"ok": True}

    return router
