"""Making route files: from stop lists (bulk import) and from recorded bus rides.

Both produce the same GeoJSON FeatureCollection that ``data/routes`` uses,
so the result can be checked and saved with :class:`RouteFiles`, edited in
the admin editor, and snapped to real roads with ``tools/snap_routes.py``.
"""

from __future__ import annotations

import math
import re
import unicodedata

from .geo import DHAKA, haversine_m
from .labelled import LabelledTrip

PALETTE = (
    "#1E88E5", "#E53935", "#43A047", "#8E24AA", "#FB8C00", "#00897B",
    "#3949AB", "#D81B60", "#6D4C41", "#546E7A", "#C0CA33", "#00ACC1",
)  # fmt: skip


def slug(text: str, max_len: int = 40) -> str:
    """'Ramjan Paribahan (Uttara)' -> 'ramjan-paribahan-uttara'."""
    text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    out = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return out[:max_len].strip("-")


def color_for(route_id: str) -> str:
    return PALETTE[sum(map(ord, route_id)) % len(PALETTE)]


def build_route_geojson(
    route_id: str,
    name: str,
    line_latlon: list[tuple[float, float]],
    stops: list[dict],
    *,
    name_bn: str = "",
    operators: list[dict] | None = None,
    aliases: list[str] | None = None,
    color: str | None = None,
    note: str = "",
    snapped: bool = False,
    info: str = "",
) -> dict:
    """A route file. ``stops`` are dicts with id, name, name_bn, lat, lon."""
    props: dict = {
        "kind": "route",
        "id": route_id,
        "name": name,
        "name_bn": name_bn,
        "color": color or color_for(route_id),
        "operators": operators or [],
        "snapped": snapped,
    }
    if aliases:
        props["aliases"] = aliases
    if note:
        props["note"] = note
    if info:
        props["info"] = info
    features = [
        {
            "type": "Feature",
            "properties": props,
            "geometry": {
                "type": "LineString",
                "coordinates": [[round(lon, 6), round(lat, 6)] for lat, lon in line_latlon],
            },
        }
    ]
    for st in stops:
        features.append(
            {
                "type": "Feature",
                "properties": {
                    "kind": "stop",
                    "id": st["id"],
                    "name": st.get("name", st["id"]),
                    "name_bn": st.get("name_bn", ""),
                },
                "geometry": {"type": "Point", "coordinates": [round(st["lon"], 6), round(st["lat"], 6)]},
            }
        )
    return {"type": "FeatureCollection", "features": features}


def simplify(points: list[tuple[float, float]], tolerance_m: float) -> list[tuple[float, float]]:
    """Douglas-Peucker on (lat, lon) points; keeps the ends."""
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


def draft_from_trip(
    trip: LabelledTrip,
    route_id: str | None = None,
    operator: str | None = None,
    tolerance_m: float = 12.0,
) -> dict:
    """A draft route from a recorded bus ride.

    The line is the ride itself, simplified. The stops are the places the
    tester tapped "bus at stop"; taps closer than 150 m are one stop. The
    stops get placeholder names for the admin to fix before saving.
    """
    if trip.label != "bus":
        raise ValueError("only bus trips can become routes")
    fixes = [f for f in trip.fixes if f.accuracy_m <= 50]
    if len(fixes) < 2:
        raise ValueError("the trip has too few good GPS fixes")
    line = simplify([(f.lat, f.lon) for f in fixes], tolerance_m)
    operator = (operator or trip.bus_name or "").strip()
    route_id = route_id or slug(operator) or slug(trip.name) or "new-route"
    route_id = route_id[:40]
    taps: list[tuple[float, float]] = []
    for _, lat, lon in trip.stops:
        if not taps or haversine_m(taps[-1][0], taps[-1][1], lat, lon) > 150:
            taps.append((lat, lon))
    first, last = line[0], line[-1]
    if not taps or haversine_m(taps[0][0], taps[0][1], *first) > 150:
        taps.insert(0, first)
    if haversine_m(taps[-1][0], taps[-1][1], *last) > 150:
        taps.append(last)
    stops = [
        {"id": f"{route_id[:30].lower()}-s{i + 1}", "name": f"Stop {i + 1}", "name_bn": "", "lat": lat, "lon": lon}
        for i, (lat, lon) in enumerate(taps)
    ]
    return build_route_geojson(
        route_id,
        operator or route_id,
        line,
        stops,
        operators=[{"name": operator, "name_bn": ""}] if operator else [],
        note=f"Drawn from recorded ride {trip.name}. Rename the stops, then save.",
        snapped=False,
    )
