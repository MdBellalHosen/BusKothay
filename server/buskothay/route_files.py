"""Reading, checking and saving the route GeoJSON files (used by the admin editor)."""

from __future__ import annotations

import json
import re
from pathlib import Path

from .routes import Route, RouteNetwork, route_from_geojson

ROUTE_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,20}$")
STOP_ID_RE = re.compile(r"^[a-z0-9_-]{1,40}$")


class RouteFiles:
    """The folder of route files; one FeatureCollection per route."""

    def __init__(self, folder: str | Path) -> None:
        self.folder = Path(folder)

    def _index(self) -> dict[str, Path]:
        out = {}
        for f in sorted(self.folder.glob("*.geojson")):
            try:
                route = route_from_geojson(json.loads(f.read_text(encoding="utf-8")), source=str(f))
            except (ValueError, KeyError, json.JSONDecodeError):
                continue
            out[route.id] = f
        return out

    def read(self, route_id: str) -> dict | None:
        path = self._index().get(route_id)
        return json.loads(path.read_text(encoding="utf-8")) if path else None

    def check(self, data: dict, replacing: str | None) -> Route:
        """Validate a route FeatureCollection against all the other routes. Raises ValueError."""
        if not isinstance(data, dict):
            raise ValueError("body must be a GeoJSON FeatureCollection")
        route = route_from_geojson(data, source="upload")
        if not ROUTE_ID_RE.match(route.id):
            raise ValueError("route id: 1-20 letters, digits, - or _")
        if replacing is not None and route.id != replacing:
            raise ValueError(f"route id in the file ({route.id}) does not match the URL ({replacing})")
        if len(route.coords_latlon) < 2:
            raise ValueError("the route line needs at least 2 points")
        if len(route.stops) < 2:
            raise ValueError("a route needs at least 2 stops")
        seen = set()
        for s in route.stops:
            if not STOP_ID_RE.match(s.id):
                raise ValueError(f"stop id {s.id!r}: use lowercase letters, digits, - or _")
            if s.id in seen:
                raise ValueError(f"stop id {s.id!r} is used twice")
            seen.add(s.id)
        others = []
        for rid, path in self._index().items():
            if rid == route.id:
                continue
            others.append(route_from_geojson(json.loads(path.read_text(encoding="utf-8")), source=str(path)))
        RouteNetwork(others + [route])  # raises ValueError if a stop is off its line
        return route

    def save(self, data: dict, replacing: str | None) -> Route:
        """Validate, then write. replacing=None creates a new route."""
        if not isinstance(data, dict):
            raise ValueError("body must be a GeoJSON FeatureCollection")
        route_id = route_from_geojson(data, source="upload").id
        index = self._index()
        if replacing is None and route_id in index:
            raise ValueError(f"route {route_id} already exists")
        if replacing is not None and replacing not in index:
            raise KeyError(replacing)
        route = self.check(data, replacing)
        path = index.get(route.id) or self.folder / f"route-{route.id.lower()}.geojson"
        self.folder.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        tmp.replace(path)
        return route

    def delete(self, route_id: str) -> None:
        index = self._index()
        if route_id not in index:
            raise KeyError(route_id)
        if len(index) == 1:
            raise ValueError("cannot delete the last route")
        index[route_id].unlink()
