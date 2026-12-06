"""Bus routes, their stops, and geometry along a route.

Each route is drawn once as a line in a GeoJSON file under ``data/routes``.
The server builds two *variants* from it: direction 0 runs the way the line
is drawn, direction 1 runs it backwards. All matching and arrival maths works
with "distance along a variant" (``s``, in metres from its start).
"""

from __future__ import annotations

import bisect
import json
import logging
import math
from dataclasses import dataclass, field
from pathlib import Path

from .geo import DHAKA, LocalProjection

log = logging.getLogger(__name__)

STOP_MAX_OFFSET_M = 80.0


@dataclass(frozen=True, slots=True)
class Stop:
    id: str
    name: str
    name_bn: str
    lat: float
    lon: float


@dataclass(frozen=True, slots=True)
class StopOnVariant:
    stop: Stop
    s: float  # distance along the variant, metres
    index: int  # order along the variant, 0-based


@dataclass(frozen=True, slots=True)
class Projection:
    s: float  # distance along the variant, metres
    offset: float  # perpendicular distance from the line, metres


class RouteVariant:
    """One direction of a route as a polyline in local metres."""

    def __init__(
        self,
        route_id: str,
        direction: int,
        coords_latlon: list[tuple[float, float]],
        proj: LocalProjection = DHAKA,
    ) -> None:
        if len(coords_latlon) < 2:
            raise ValueError(f"route {route_id} needs at least 2 points")
        self.route_id = route_id
        self.direction = direction
        self.key = f"{route_id}:{direction}"
        self.proj = proj
        self.xs: list[float] = []
        self.ys: list[float] = []
        for lat, lon in coords_latlon:
            x, y = proj.to_xy(lat, lon)
            self.xs.append(x)
            self.ys.append(y)
        # Per-segment constants for fast projection.
        self._dx: list[float] = []
        self._dy: list[float] = []
        self._len2: list[float] = []
        self._len: list[float] = []
        self.cum: list[float] = [0.0]
        for i in range(len(self.xs) - 1):
            dx = self.xs[i + 1] - self.xs[i]
            dy = self.ys[i + 1] - self.ys[i]
            l2 = dx * dx + dy * dy
            seg_len = math.sqrt(l2)
            self._dx.append(dx)
            self._dy.append(dy)
            self._len2.append(l2)
            self._len.append(seg_len)
            self.cum.append(self.cum[-1] + seg_len)
        self.length: float = self.cum[-1]
        self.stops: list[StopOnVariant] = []
        self.min_x = min(self.xs)
        self.max_x = max(self.xs)
        self.min_y = min(self.ys)
        self.max_y = max(self.ys)

    # ------------------------------------------------------------------ geometry
    def bbox_distance(self, x: float, y: float) -> float:
        """Lower bound on the distance from (x, y) to the line."""
        dx = max(self.min_x - x, 0.0, x - self.max_x)
        dy = max(self.min_y - y, 0.0, y - self.max_y)
        return math.hypot(dx, dy)

    def project(
        self,
        x: float,
        y: float,
        s_min: float = -math.inf,
        s_max: float = math.inf,
    ) -> Projection:
        """Closest point on the line, optionally limited to s in [s_min, s_max]."""
        best_d2 = math.inf
        best_s = 0.0
        xs, ys, cum = self.xs, self.ys, self.cum
        restricted = s_min > -math.inf or s_max < math.inf
        for i in range(len(self._dx)):
            seg_start = cum[i]
            seg_end = cum[i + 1]
            if restricted and (seg_end < s_min or seg_start > s_max):
                continue
            ax, ay = xs[i], ys[i]
            dx, dy, l2 = self._dx[i], self._dy[i], self._len2[i]
            if l2 <= 0.0:
                t = 0.0
            else:
                t = ((x - ax) * dx + (y - ay) * dy) / l2
            # Keep t inside both the segment and the allowed s window.
            lo, hi = 0.0, 1.0
            if restricted and self._len[i] > 0:
                lo = max(0.0, (s_min - seg_start) / self._len[i])
                hi = min(1.0, (s_max - seg_start) / self._len[i])
            t = min(max(t, lo), hi)
            px = ax + t * dx
            py = ay + t * dy
            d2 = (px - x) ** 2 + (py - y) ** 2
            if d2 < best_d2:
                best_d2 = d2
                best_s = seg_start + t * self._len[i]
        if math.isinf(best_d2):
            # Window fell outside the line: fall back to the whole line.
            return self.project(x, y)
        return Projection(s=best_s, offset=math.sqrt(best_d2))

    def project_latlon(self, lat: float, lon: float) -> Projection:
        x, y = self.proj.to_xy(lat, lon)
        return self.project(x, y)

    def point_at(self, s: float) -> tuple[float, float]:
        """(x, y) at distance s along the line, clamped to its ends."""
        s = min(max(s, 0.0), self.length)
        i = bisect.bisect_right(self.cum, s) - 1
        i = min(max(i, 0), len(self._len) - 1)
        seg_len = self._len[i]
        t = 0.0 if seg_len <= 0 else (s - self.cum[i]) / seg_len
        return self.xs[i] + t * self._dx[i], self.ys[i] + t * self._dy[i]

    def latlon_at(self, s: float) -> tuple[float, float]:
        x, y = self.point_at(s)
        return self.proj.to_latlon(x, y)

    # --------------------------------------------------------------------- stops
    def next_stop(self, s: float) -> StopOnVariant | None:
        for st in self.stops:
            if st.s > s + 5.0:
                return st
        return None

    def stop_s(self, stop_id: str) -> float | None:
        for st in self.stops:
            if st.stop.id == stop_id:
                return st.s
        return None


@dataclass
class Route:
    id: str
    name: str
    name_bn: str
    color: str
    coords_latlon: list[tuple[float, float]]
    stops: list[Stop]
    variants: tuple[RouteVariant, RouteVariant] = field(repr=False, default=None)  # type: ignore[assignment]
    note: str = ""

    def to_summary(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "name_bn": self.name_bn,
            "color": self.color,
            "length_m": round(self.variants[0].length),
            "directions": [
                {
                    "direction": v.direction,
                    "from": v.stops[0].stop.name if v.stops else None,
                    "to": v.stops[-1].stop.name if v.stops else None,
                }
                for v in self.variants
            ],
        }

    def to_detail(self) -> dict:
        d = self.to_summary()
        d["note"] = self.note
        d["geometry"] = {
            "type": "LineString",
            "coordinates": [[lon, lat] for lat, lon in self.coords_latlon],
        }
        d["stops"] = {
            str(v.direction): [
                {
                    "id": st.stop.id,
                    "name": st.stop.name,
                    "name_bn": st.stop.name_bn,
                    "lat": st.stop.lat,
                    "lon": st.stop.lon,
                    "s_m": round(st.s),
                    "index": st.index,
                }
                for st in v.stops
            ]
            for v in self.variants
        }
        return d


class RouteNetwork:
    """All routes, stops and route variants known to the server."""

    def __init__(self, routes: list[Route], proj: LocalProjection = DHAKA) -> None:
        self.proj = proj
        self.routes: dict[str, Route] = {}
        self.variants: dict[str, RouteVariant] = {}
        self.stops: dict[str, Stop] = {}
        for route in routes:
            self._add(route)

    def _add(self, route: Route) -> None:
        if route.id in self.routes:
            raise ValueError(f"duplicate route id: {route.id}")
        fwd = RouteVariant(route.id, 0, route.coords_latlon, self.proj)
        rev = RouteVariant(route.id, 1, list(reversed(route.coords_latlon)), self.proj)
        for variant in (fwd, rev):
            placed: list[tuple[float, Stop]] = []
            for stop in route.stops:
                p = variant.project_latlon(stop.lat, stop.lon)
                if p.offset > STOP_MAX_OFFSET_M:
                    raise ValueError(
                        f"stop {stop.id} is {p.offset:.0f} m from route {route.id}; "
                        f"move it onto the line (limit {STOP_MAX_OFFSET_M:.0f} m)"
                    )
                placed.append((p.s, stop))
            placed.sort(key=lambda item: item[0])
            variant.stops = [StopOnVariant(stop=st, s=s, index=i) for i, (s, st) in enumerate(placed)]
        route.variants = (fwd, rev)
        self.routes[route.id] = route
        self.variants[fwd.key] = fwd
        self.variants[rev.key] = rev
        for stop in route.stops:
            existing = self.stops.get(stop.id)
            if existing is None:
                self.stops[stop.id] = stop
            elif (abs(existing.lat - stop.lat) + abs(existing.lon - stop.lon)) > 0.001:
                log.warning("stop %s has different coordinates in route %s", stop.id, route.id)

    def variants_serving(self, stop_id: str) -> list[tuple[RouteVariant, float]]:
        out = []
        for v in self.variants.values():
            s = v.stop_s(stop_id)
            if s is not None:
                out.append((v, s))
        return out

    # ---------------------------------------------------------------- loading
    @classmethod
    def from_geojson_dir(cls, path: str | Path) -> "RouteNetwork":
        path = Path(path)
        files = sorted(path.glob("*.geojson"))
        if not files:
            raise FileNotFoundError(f"no .geojson route files in {path}")
        return cls([load_route_file(f) for f in files])


def load_route_file(path: str | Path) -> Route:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return route_from_geojson(data, source=str(path))


def route_from_geojson(data: dict, source: str = "<geojson>") -> Route:
    if data.get("type") != "FeatureCollection":
        raise ValueError(f"{source}: expected a FeatureCollection")
    line = None
    stops: list[Stop] = []
    for feat in data.get("features", []):
        props = feat.get("properties") or {}
        geom = feat.get("geometry") or {}
        kind = props.get("kind")
        if kind == "route":
            if geom.get("type") != "LineString":
                raise ValueError(f"{source}: route feature must be a LineString")
            if line is not None:
                raise ValueError(f"{source}: only one route line per file")
            line = (props, geom["coordinates"])
        elif kind == "stop":
            if geom.get("type") != "Point":
                raise ValueError(f"{source}: stop feature must be a Point")
            lon, lat = geom["coordinates"][:2]
            stops.append(
                Stop(
                    id=str(props["id"]),
                    name=str(props.get("name", props["id"])),
                    name_bn=str(props.get("name_bn", "")),
                    lat=float(lat),
                    lon=float(lon),
                )
            )
    if line is None:
        raise ValueError(f"{source}: no feature with properties.kind = 'route'")
    props, coords = line
    return Route(
        id=str(props["id"]),
        name=str(props.get("name", props["id"])),
        name_bn=str(props.get("name_bn", "")),
        color=str(props.get("color", "#1E88E5")),
        coords_latlon=[(float(lat), float(lon)) for lon, lat, *_ in coords],
        stops=stops,
        note=str(props.get("note", "")),
    )
