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
class Operator:
    """A bus company (paribahan) that runs buses on a route."""

    name: str
    name_bn: str = ""

    def to_dict(self) -> dict:
        return {"name": self.name, "name_bn": self.name_bn}


@dataclass(frozen=True, slots=True)
class StopOnVariant:
    stop: Stop
    s: float  # distance along the variant, metres
    index: int  # order along the variant, 0-based


@dataclass(frozen=True, slots=True)
class Projection:
    s: float  # distance along the variant, metres
    offset: float  # perpendicular distance from the line, metres


SEG_CELL_M = 250.0  # per-line segment index cell size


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
        # Segments by grid cell, for "is the line within d of this point?" without a full scan.
        self._cells: dict[tuple[int, int], list[int]] = {}
        c = SEG_CELL_M
        for i in range(len(self._dx)):
            x0, x1 = sorted((self.xs[i], self.xs[i + 1]))
            y0, y1 = sorted((self.ys[i], self.ys[i + 1]))
            for cx in range(math.floor(x0 / c), math.floor(x1 / c) + 1):
                for cy in range(math.floor(y0 / c), math.floor(y1 / c) + 1):
                    self._cells.setdefault((cx, cy), []).append(i)

    # ------------------------------------------------------------------ geometry
    def bbox_distance(self, x: float, y: float) -> float:
        """Lower bound on the distance from (x, y) to the line."""
        dx = max(self.min_x - x, 0.0, x - self.max_x)
        dy = max(self.min_y - y, 0.0, y - self.max_y)
        return math.hypot(dx, dy)

    def _segments_near(self, x: float, y: float, radius: float) -> list[int]:
        c = SEG_CELL_M
        found: set[int] = set()
        for cx in range(math.floor((x - radius) / c), math.floor((x + radius) / c) + 1):
            for cy in range(math.floor((y - radius) / c), math.floor((y + radius) / c) + 1):
                found.update(self._cells.get((cx, cy), ()))
        return sorted(found)

    def project(
        self,
        x: float,
        y: float,
        s_min: float = -math.inf,
        s_max: float = math.inf,
        max_dist: float = math.inf,
    ) -> Projection:
        """Closest point on the line, optionally limited to s in [s_min, s_max].

        With ``max_dist``, only segments that may lie within that distance are
        checked; if none does, the offset is infinite (the caller treats the
        line as far away).
        """
        best_d2 = math.inf
        best_s = 0.0
        xs, ys, cum = self.xs, self.ys, self.cum
        restricted = s_min > -math.inf or s_max < math.inf
        if restricted:
            lo_i = max(bisect.bisect_right(cum, s_min) - 1, 0)
            hi_i = min(bisect.bisect_left(cum, s_max), len(self._dx) - 1)
            segments = range(lo_i, hi_i + 1)
        elif max_dist < math.inf:
            segments = self._segments_near(x, y, max_dist)
            if not segments:
                return Projection(s=0.0, offset=math.inf)
        else:
            segments = range(len(self._dx))
        for i in segments:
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
            return self.project(x, y, max_dist=max_dist)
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
    operators: list[Operator] = field(default_factory=list)
    aliases: list[str] = field(default_factory=list)
    snapped: bool = False
    info: str = ""  # service type and hours, e.g. "Sitting Service · 6 AM - 11 PM"

    @property
    def title(self) -> str:
        """What riders call it: the company name if there is one, else the route name."""
        return self.operators[0].name if self.operators else self.name

    def to_summary(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "name_bn": self.name_bn,
            "color": self.color,
            "operators": [o.to_dict() for o in self.operators],
            "aliases": list(self.aliases),
            "snapped": self.snapped,
            "info": self.info,
            "length_m": round(self.variants[0].length),
            "directions": [
                {
                    "direction": v.direction,
                    "from": v.stops[0].stop.name if v.stops else None,
                    "to": v.stops[-1].stop.name if v.stops else None,
                    "from_bn": v.stops[0].stop.name_bn if v.stops else None,
                    "to_bn": v.stops[-1].stop.name_bn if v.stops else None,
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


GRID_CELL_M = 500.0  # spatial index cell size
GRID_PAD_M = 250.0  # routes are indexed this far beyond their line


class RouteNetwork:
    """All routes, stops and route variants known to the server.

    A grid index finds the routes near a point without looking at every
    route, so a network of several hundred Dhaka routes stays fast.
    """

    def __init__(self, routes: list[Route], proj: LocalProjection = DHAKA) -> None:
        self.proj = proj
        self.routes: dict[str, Route] = {}
        self.variants: dict[str, RouteVariant] = {}
        self.stops: dict[str, Stop] = {}
        self._grid: dict[tuple[int, int], set[str]] = {}
        for route in routes:
            self._add(route)

    # ---------------------------------------------------------------- spatial
    def _index_route(self, route: Route) -> None:
        v = route.variants[0]
        pad = GRID_PAD_M
        for i in range(len(v.xs) - 1):
            x0, x1 = sorted((v.xs[i], v.xs[i + 1]))
            y0, y1 = sorted((v.ys[i], v.ys[i + 1]))
            for cx in range(math.floor((x0 - pad) / GRID_CELL_M), math.floor((x1 + pad) / GRID_CELL_M) + 1):
                for cy in range(math.floor((y0 - pad) / GRID_CELL_M), math.floor((y1 + pad) / GRID_CELL_M) + 1):
                    self._grid.setdefault((cx, cy), set()).add(route.id)

    def routes_near_xy(self, x: float, y: float, radius_m: float = 0.0) -> set[str]:
        """Route ids that may pass within GRID_PAD_M + radius_m of (x, y).

        Every route that really is that close is in the result; a few more may be.
        """
        r = max(radius_m, 0.0)
        out: set[str] = set()
        for cx in range(math.floor((x - r) / GRID_CELL_M), math.floor((x + r) / GRID_CELL_M) + 1):
            for cy in range(math.floor((y - r) / GRID_CELL_M), math.floor((y + r) / GRID_CELL_M) + 1):
                out |= self._grid.get((cx, cy), set())
        return out

    def routes_near(self, lat: float, lon: float, radius_m: float) -> list[tuple[Route, float]]:
        """(route, walking-line distance in metres) for routes within radius_m, nearest first."""
        x, y = self.proj.to_xy(lat, lon)
        out = []
        for rid in self.routes_near_xy(x, y, max(radius_m - GRID_PAD_M, 0.0)):
            route = self.routes[rid]
            d = route.variants[0].project(x, y).offset
            if d <= radius_m:
                out.append((route, d))
        out.sort(key=lambda item: item[1])
        return out

    # ----------------------------------------------------------------- search
    def search(self, query: str, limit: int = 30) -> list[tuple[Route, str]]:
        """Routes whose company, name, alias or stops match the query, best first.

        Matching forgives the usual spelling differences of Bangla names in
        English letters (Ramjan, Romjan, Ramzan) and also works in Bangla.
        """
        from .search import match_score

        scored = []
        for route in self.routes.values():
            best = (0.0, "")
            fields: list[tuple[str, str, float]] = []
            for op in route.operators:
                fields += [(op.name, "operator", 1.0), (op.name_bn, "operator", 1.0)]
            fields += [(a, "alias", 0.95) for a in route.aliases]
            fields += [(route.name, "name", 0.9), (route.name_bn, "name", 0.9), (route.id, "id", 0.9)]
            for st in route.stops:
                fields += [(st.name, "stop", 0.6), (st.name_bn, "stop", 0.6)]
            for text, why, weight in fields:
                if not text:
                    continue
                sc = match_score(query, text) * weight
                if sc > best[0]:
                    best = (sc, why)
            if best[0] > 0:
                scored.append((best[0], route, best[1]))
        scored.sort(key=lambda item: (-item[0], item[1].title.lower()))
        return [(route, why) for _, route, why in scored[:limit]]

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
        self._index_route(route)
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


LINE_TOLERANCE_M = 4.0  # road-snapped lines have a point every few metres; keep the shape, drop the rest


def simplify_line(points: list[tuple[float, float]], tolerance_m: float = LINE_TOLERANCE_M) -> list[tuple[float, float]]:
    """Douglas-Peucker on (lat, lon) points, keeping both ends.

    A route snapped to roads has about a thousand points; within 4 m a
    quarter of them keep the same shape, which makes matching, the
    /network download and the phones' ride detection several times faster.
    """
    if len(points) < 3:
        return list(points)
    xy = [DHAKA.to_xy(lat, lon) for lat, lon in points]
    keep = [False] * len(points)
    keep[0] = keep[-1] = True
    stack = [(0, len(points) - 1)]
    while stack:
        a, b = stack.pop()
        ax, ay = xy[a]
        bx, by = xy[b]
        dx, dy = bx - ax, by - ay
        l2 = dx * dx + dy * dy
        worst, worst_i = -1.0, -1
        for i in range(a + 1, b):
            px, py = xy[i]
            t = 0.0 if l2 == 0 else max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / l2))
            d = math.hypot(px - (ax + t * dx), py - (ay + t * dy))
            if d > worst:
                worst, worst_i = d, i
        if worst > tolerance_m:
            keep[worst_i] = True
            stack += [(a, worst_i), (worst_i, b)]
    return [p for p, k in zip(points, keep) if k]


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
    operators = []
    raw_ops = props.get("operators") or []
    if not isinstance(raw_ops, list):
        raise ValueError(f"{source}: operators must be a list")
    for op in raw_ops:
        if isinstance(op, str):
            op = {"name": op}
        if not isinstance(op, dict) or not str(op.get("name", "")).strip():
            raise ValueError(f"{source}: each operator needs a name")
        operators.append(Operator(name=str(op["name"]).strip(), name_bn=str(op.get("name_bn", "")).strip()))
    aliases = props.get("aliases") or []
    if not isinstance(aliases, list):
        raise ValueError(f"{source}: aliases must be a list")
    return Route(
        id=str(props["id"]),
        name=str(props.get("name", props["id"])),
        name_bn=str(props.get("name_bn", "")),
        color=str(props.get("color", "#1E88E5")),
        coords_latlon=simplify_line([(float(lat), float(lon)) for lon, lat, *_ in coords]),
        stops=stops,
        note=str(props.get("note", "")),
        operators=operators,
        aliases=[str(a).strip() for a in aliases if str(a).strip()],
        snapped=bool(props.get("snapped", False)),
        info=str(props.get("info", "")),
    )
