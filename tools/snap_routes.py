"""Make imported routes follow real roads, using the free OSRM demo server.

    python -m tools.snap_routes                 # every route not snapped yet
    python -m tools.snap_routes --route ramjan  # just one
    python -m tools.snap_routes --all           # redo all of them

Run it on a computer with internet. For each route it asks OSRM for the
driving path through the stops in order, replaces the straight lines with
that path, and moves each stop onto the road (stops that move more than
150 m are reported: check those in the admin editor). The demo server
allows about one request a second, so this waits between requests; 300
routes take a few minutes. A car route is a good guess
for a bus route but not always right (one-way streets, bus-only turns):
look at each route once in the admin editor.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

_SERVER = Path(__file__).resolve().parents[1] / "server"
if str(_SERVER) not in sys.path:
    sys.path.insert(0, str(_SERVER))

from buskothay.geo import haversine_m  # noqa: E402
from buskothay.routes import RouteNetwork, route_from_geojson  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
OSRM_DEMO = "https://router.project-osrm.org"
MAX_WAYPOINTS = 25  # per request; longer routes are done in overlapping pieces
MAX_STOP_MOVE_M = 150.0

Fetch = Callable[[str], dict]


def http_fetch(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": "BusKothay route snapper (student project)"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def snap_waypoints(
    points: list[tuple[float, float]], fetch: Fetch, osrm: str, pause_s: float
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """(road line, snapped waypoints) for (lat, lon) waypoints in order."""
    line: list[tuple[float, float]] = []
    snapped: list[tuple[float, float]] = []
    start = 0
    first = True
    while start < len(points) - 1:
        chunk = points[start : start + MAX_WAYPOINTS]
        if not first and pause_s > 0:
            time.sleep(pause_s)
        first = False
        coords = ";".join(f"{lon:.6f},{lat:.6f}" for lat, lon in chunk)
        data = fetch(f"{osrm.rstrip('/')}/route/v1/driving/{coords}?overview=full&geometries=geojson")
        if data.get("code") != "Ok":
            raise RuntimeError(data.get("message") or data.get("code") or "OSRM error")
        piece = [(lat, lon) for lon, lat in data["routes"][0]["geometry"]["coordinates"]]
        wps = [(w["location"][1], w["location"][0]) for w in data["waypoints"]]
        if line:
            piece = piece[1:]  # the joint point is already there
            wps = wps[1:]
        line += piece
        snapped += wps
        start += len(chunk) - 1
    return line, snapped


def snap_route_file(path: Path, fetch: Fetch, osrm: str = OSRM_DEMO, pause_s: float = 1.0) -> list[str]:
    """Snap one route file in place. Returns warnings (stops it could not move)."""
    data = json.loads(path.read_text(encoding="utf-8"))
    route = route_from_geojson(data, source=str(path))
    # Stops in riding order of direction 0.
    net = RouteNetwork([route])
    ordered = [st.stop for st in route.variants[0].stops]
    line, snapped = snap_waypoints([(s.lat, s.lon) for s in ordered], fetch, osrm, pause_s)
    if len(line) < 2:
        raise RuntimeError("OSRM returned an empty path")
    warnings = []
    new_pos = {}
    for stop, (lat, lon) in zip(ordered, snapped):
        moved = haversine_m(stop.lat, stop.lon, lat, lon)
        # Every stop goes onto the road, or it would not lie on the new line.
        # A long move usually means the stop's position was only approximate,
        # but it can also mean the wrong road: report it for a look.
        new_pos[stop.id] = (lat, lon)
        if moved > MAX_STOP_MOVE_M:
            warnings.append(f"{route.id}: stop {stop.id} moved {moved:.0f} m onto the nearest road; check it in the admin editor")
    for feat in data["features"]:
        props = feat.get("properties") or {}
        if props.get("kind") == "route":
            feat["geometry"]["coordinates"] = [[round(lon, 6), round(lat, 6)] for lat, lon in line]
            props["snapped"] = True
            if props.get("note", "").startswith(("Imported from a stop list", "Sample route")):
                props["note"] = "Snapped to roads with OSRM. Check it once in the admin editor."
        elif props.get("kind") == "stop" and props.get("id") in new_pos:
            lat, lon = new_pos[props["id"]]
            feat["geometry"]["coordinates"] = [round(lon, 6), round(lat, 6)]
    del net
    RouteNetwork([route_from_geojson(data, source=str(path))])  # every stop must be on the new line
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    tmp.replace(path)
    return warnings


def main(argv: list[str] | None = None, fetch: Fetch = http_fetch) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--dir", default=str(REPO / "data" / "routes"))
    ap.add_argument("--route", action="append", help="only this route id (can repeat)")
    ap.add_argument("--all", action="store_true", help="also redo routes that are already snapped")
    ap.add_argument("--osrm", default=OSRM_DEMO, help="OSRM server (default: the free demo server)")
    ap.add_argument("--pause", type=float, default=1.1, help="seconds between requests")
    args = ap.parse_args(argv)

    todo = []
    for f in sorted(Path(args.dir).glob("*.geojson")):
        data = json.loads(f.read_text(encoding="utf-8"))
        route = route_from_geojson(data, source=str(f))
        if args.route and route.id not in args.route:
            continue
        if route.snapped and not args.all and not args.route:
            continue
        todo.append((route.id, f))
    if not todo:
        print("Nothing to snap (all routes are snapped already; use --all to redo them).")
        return 0
    failed = 0
    for n, (rid, f) in enumerate(todo, start=1):
        if n > 1 and args.pause > 0:
            time.sleep(args.pause)
        try:
            warnings = snap_route_file(f, fetch, args.osrm, args.pause)
        except (urllib.error.URLError, RuntimeError, ValueError, KeyError, TimeoutError) as exc:
            failed += 1
            print(f"[{n}/{len(todo)}] {rid}: FAILED ({exc}); file left as it was")
            continue
        print(f"[{n}/{len(todo)}] {rid}: snapped")
        for w in warnings:
            print(f"    warning: {w}")
    print(f"Done: {len(todo) - failed} snapped, {failed} failed. Restart the server (or save in admin) to load them.")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
