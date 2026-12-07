"""Bulk-add bus routes from two CSV files (no map work needed).

    python -m tools.import_routes --stops data/import/stops.csv --buses data/import/buses.csv

``stops.csv`` is the list of known stops (a gazetteer)::

    id,name,name_bn,lat,lon,aliases
    rampura-bridge,Rampura Bridge,রামপুরা ব্রিজ,23.7685,90.4230,Rampura

``buses.csv`` has one row per bus company route; ``via`` lists its stops in
riding order, separated by ``>``. A stop can be named by its id, English
name, Bangla name or one of its aliases; spelling differences such as
Motijeel/Motijheel are forgiven::

    route_id,company,company_bn,other_names,via,service,hours
    ramjan,Ramjan Paribahan,রমজান পরিবহন,Romjan;Ramzan,Abdullahpur > Airport > Kuril > Badda > Rampura,Sitting,6 AM - 11 PM

``service`` (seating, ticket or check system) and ``hours`` are optional.

``route_id`` may be left empty: it is made from the company name. Each route
becomes ``route-<id>.geojson`` in the output folder. The line goes straight
from stop to stop; run ``python -m tools.snap_routes`` afterwards (on a
computer with internet) to make it follow the real roads.
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from dataclasses import dataclass
from pathlib import Path

_SERVER = Path(__file__).resolve().parents[1] / "server"
if str(_SERVER) not in sys.path:
    sys.path.insert(0, str(_SERVER))

from buskothay.route_draft import build_route_geojson, slug  # noqa: E402
from buskothay.route_files import ROUTE_ID_RE, STOP_ID_RE  # noqa: E402
from buskothay.routes import RouteNetwork, load_route_file  # noqa: E402
from buskothay.search import normalize, sound_key  # noqa: E402

REPO = Path(__file__).resolve().parents[1]
UNSNAPPED_NOTE = "Imported from a stop list: straight lines between stops. Run tools.snap_routes to follow the roads."


@dataclass
class GazStop:
    id: str
    name: str
    name_bn: str
    lat: float
    lon: float
    aliases: list[str]

    def as_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "name_bn": self.name_bn, "lat": self.lat, "lon": self.lon}


class Gazetteer:
    """Looks up stops by id, name, Bangla name or alias."""

    def __init__(self, stops: list[GazStop]) -> None:
        self.stops = {s.id: s for s in stops}
        self._exact: dict[str, set[str]] = {}
        self._sound: dict[str, set[str]] = {}
        for s in stops:
            for label in [s.id, s.name, s.name_bn, *s.aliases]:
                if not label:
                    continue
                n = normalize(label.replace("-", " "))
                self._exact.setdefault(n, set()).add(s.id)
                key = " ".join(sound_key(w) for w in n.split())
                self._sound.setdefault(key, set()).add(s.id)

    def find(self, ref: str) -> tuple[GazStop | None, str]:
        """(stop, problem). problem is '' when exactly one stop matches."""
        ref = ref.strip()
        if ref in self.stops:
            return self.stops[ref], ""
        n = normalize(ref.replace("-", " "))
        hits = self._exact.get(n) or set()
        if not hits:
            # Spelling differences (Motijeel = Motijheel), but only for longer
            # names: short sound keys collide (Diabari and Adabor are both 'dbr').
            key = " ".join(sound_key(w) for w in n.split())
            if len(key.replace(" ", "")) >= 5:
                hits = self._sound.get(key) or set()
        if len(hits) == 1:
            return self.stops[next(iter(hits))], ""
        if not hits:
            return None, f"unknown stop {ref!r}"
        return None, f"stop {ref!r} could mean {', '.join(sorted(hits))}; use the id"

    @classmethod
    def from_csv(cls, path: str | Path) -> "Gazetteer":
        stops = []
        with open(path, newline="", encoding="utf-8-sig") as fh:
            for i, row in enumerate(csv.DictReader(fh), start=2):
                try:
                    sid = (row.get("id") or "").strip() or slug(row["name"])
                    if not STOP_ID_RE.match(sid):
                        raise ValueError(f"id {sid!r}: use lowercase letters, digits, - or _")
                    lat, lon = float(row["lat"]), float(row["lon"])
                    if not (20.5 <= lat <= 26.7 and 88.0 <= lon <= 92.7):
                        raise ValueError("lat/lon is outside Bangladesh (columns swapped?)")
                except (KeyError, ValueError) as exc:
                    raise ValueError(f"{path} line {i}: {exc}") from exc
                aliases = [a.strip() for a in (row.get("aliases") or "").split(";") if a.strip()]
                stops.append(
                    GazStop(sid, (row.get("name") or sid).strip(), (row.get("name_bn") or "").strip(), lat, lon, aliases)
                )
        ids = [s.id for s in stops]
        dupes = {x for x in ids if ids.count(x) > 1}
        if dupes:
            raise ValueError(f"{path}: stop ids used twice: {', '.join(sorted(dupes))}")
        return cls(stops)


def build_routes(gaz: Gazetteer, buses_csv: str | Path) -> tuple[list[dict], list[str]]:
    """(route FeatureCollections, problems). Rows with problems are skipped."""
    routes: list[dict] = []
    problems: list[str] = []
    seen: set[str] = set()
    with open(buses_csv, newline="", encoding="utf-8-sig") as fh:
        for i, row in enumerate(csv.DictReader(fh), start=2):
            where = f"{buses_csv} line {i}"
            company = (row.get("company") or "").strip()
            route_id = (row.get("route_id") or "").strip() or slug(company)
            if not company:
                problems.append(f"{where}: company is empty")
                continue
            if not ROUTE_ID_RE.match(route_id):
                problems.append(f"{where}: route_id {route_id!r}: 1-40 letters, digits, - or _")
                continue
            if route_id in seen:
                problems.append(f"{where}: route_id {route_id!r} is used twice (give each row its own route_id)")
                continue
            refs = [r for r in (row.get("via") or "").split(">") if r.strip()]
            stops, bad = [], []
            for ref in refs:
                stop, problem = gaz.find(ref)
                if stop is None:
                    bad.append(problem)
                elif not stops or stops[-1].id != stop.id:
                    stops.append(stop)
            if bad:
                problems.append(f"{where} ({company}): " + "; ".join(bad))
                continue
            if len({s.id for s in stops}) < 2:
                problems.append(f"{where} ({company}): needs at least 2 different stops in 'via'")
                continue
            # A stop listed twice (a loop route) is kept once, at its first visit.
            unique, ids = [], set()
            for s in stops:
                if s.id not in ids:
                    unique.append(s)
                    ids.add(s.id)
            seen.add(route_id)
            others = [o.strip() for o in (row.get("other_names") or "").split(";") if o.strip()]
            info = " · ".join(x for x in ((row.get("service") or "").strip(), (row.get("hours") or "").strip()) if x)
            routes.append(
                build_route_geojson(
                    route_id,
                    f"{stops[0].name} - {stops[-1].name}",
                    [(s.lat, s.lon) for s in stops],
                    [s.as_dict() for s in unique],
                    name_bn=f"{stops[0].name_bn} - {stops[-1].name_bn}" if stops[0].name_bn and stops[-1].name_bn else "",
                    operators=[{"name": company, "name_bn": (row.get("company_bn") or "").strip()}],
                    aliases=others,
                    color=(row.get("color") or "").strip() or None,
                    note=UNSNAPPED_NOTE,
                    info=info,
                )
            )
    return routes, problems


def write_routes(routes: list[dict], out_dir: Path, force: bool) -> tuple[list[Path], list[str]]:
    out_dir.mkdir(parents=True, exist_ok=True)
    existing = {}
    for f in out_dir.glob("*.geojson"):
        try:
            existing[load_route_file(f).id] = f
        except (ValueError, KeyError, json.JSONDecodeError):
            continue
    written, problems = [], []
    for fc in routes:
        rid = fc["features"][0]["properties"]["id"]
        path = existing.get(rid, out_dir / f"route-{rid.lower()}.geojson")
        if path.exists() and not force:
            problems.append(f"route {rid}: {path.name} already exists (use --force to replace it)")
            continue
        path.write_text(json.dumps(fc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        written.append(path)
    return written, problems


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--stops", default=str(REPO / "data" / "import" / "stops.csv"))
    ap.add_argument("--buses", required=True)
    ap.add_argument("--out", default=str(REPO / "data" / "routes"))
    ap.add_argument("--force", action="store_true", help="replace route files that already exist")
    ap.add_argument("--dry-run", action="store_true", help="check only, write nothing")
    args = ap.parse_args(argv)

    try:
        gaz = Gazetteer.from_csv(args.stops)
        routes, problems = build_routes(gaz, args.buses)
    except (OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    if args.dry_run:
        written: list[Path] = []
    else:
        written, more = write_routes(routes, Path(args.out), args.force)
        problems += more
    for p in problems:
        print(f"skipped: {p}")
    if not args.dry_run:
        try:
            net = RouteNetwork.from_geojson_dir(args.out)
        except (ValueError, FileNotFoundError) as exc:
            print(f"error: the route folder does not load: {exc}", file=sys.stderr)
            return 2
        print(f"Wrote {len(written)} route file(s) to {args.out}; the folder now has {len(net.routes)} routes.")
    else:
        print(f"{len(routes)} route(s) are ready to import; {len(problems)} problem(s).")
    if routes and not args.dry_run:
        print("Next: python -m tools.snap_routes   (makes the lines follow real roads; needs internet)")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
