"""Labelled trips: ground truth recorded by testers during the pilot.

A tester picks how they are travelling (bus, rickshaw, CNG, ...), records the
trip with the app's recorder, and taps "bus at stop" each time the bus stops
at a bus stop. The file is JSON Lines:

    {"type": "meta", "version": 1, "label": "bus", "route_id": "A", "bus_name": "Ramjan Paribahan", "started": 1802224800000}
    {"type": "fix", "ts": 1802224805000, "lat": 23.80, "lon": 90.36, "accuracy_m": 8, "speed_mps": 6.1}
    {"type": "stop", "ts": 1802224860000, "lat": 23.79, "lon": 90.37}
    {"type": "end", "ts": 1802225400000}

``bus_name`` (optional) is the company name written on the bus. A bus trip
with a name but no known route is how riders map a new route: the admin
page turns it into a draft route.

Times are unix milliseconds, as Android reports them. Testers record with
their consent, so these files keep the full trace; they carry no device ID.
"""

from __future__ import annotations

import json
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

LABELS = ("bus", "rickshaw", "cng", "car", "motorbike", "walk", "other")
MAX_LINES = 20_000
MAX_BYTES = 5_000_000
_ID_RE = re.compile(r"^[0-9a-z-]{8,80}$")


@dataclass
class LabelledFix:
    ts: float  # seconds
    lat: float
    lon: float
    accuracy_m: float
    speed_mps: float | None


@dataclass
class LabelledTrip:
    label: str
    route_id: str | None
    started: float  # seconds
    fixes: list[LabelledFix] = field(default_factory=list)
    stops: list[tuple[float, float, float]] = field(default_factory=list)  # ts, lat, lon
    ended: float | None = None
    name: str = ""
    bus_name: str = ""

    def summary(self) -> dict:
        return {
            "id": self.name,
            "label": self.label,
            "route_id": self.route_id,
            "bus_name": self.bus_name,
            "started": round(self.started, 1),
            "duration_s": round((self.fixes[-1].ts - self.fixes[0].ts) if len(self.fixes) > 1 else 0.0),
            "fixes": len(self.fixes),
            "stops": len(self.stops),
        }


def _ms(value: object, what: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{what}: ts must be a number (unix milliseconds)")
    return float(value) / 1000.0


def _num(d: dict, key: str, what: str) -> float:
    v = d.get(key)
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise ValueError(f"{what}: {key} must be a number")
    return float(v)


def parse_trip(text: str, name: str = "") -> LabelledTrip:
    """Parse and validate a labelled trip file. Raises ValueError with a line number."""
    if len(text.encode("utf-8")) > MAX_BYTES:
        raise ValueError(f"file too large (limit {MAX_BYTES // 1_000_000} MB)")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValueError("empty file")
    if len(lines) > MAX_LINES:
        raise ValueError(f"too many lines (limit {MAX_LINES})")
    trip: LabelledTrip | None = None
    for i, line in enumerate(lines, start=1):
        what = f"line {i}"
        try:
            d = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValueError(f"{what}: not JSON") from exc
        if not isinstance(d, dict):
            raise ValueError(f"{what}: expected an object")
        kind = d.get("type")
        if i == 1:
            if kind != "meta":
                raise ValueError("line 1 must be the meta line")
            label = d.get("label")
            if label not in LABELS:
                raise ValueError(f"line 1: label must be one of {', '.join(LABELS)}")
            route_id = d.get("route_id")
            if route_id is not None and not isinstance(route_id, str):
                raise ValueError("line 1: route_id must be a string or null")
            bus_name = d.get("bus_name") or ""
            if not isinstance(bus_name, str) or len(bus_name) > 60:
                raise ValueError("line 1: bus_name must be text of up to 60 characters")
            trip = LabelledTrip(
                label=label,
                route_id=route_id,
                started=_ms(d.get("started"), what),
                name=name,
                bus_name=bus_name.strip(),
            )
            continue
        assert trip is not None
        if kind == "fix":
            lat = _num(d, "lat", what)
            lon = _num(d, "lon", what)
            if not (-90 <= lat <= 90 and -180 <= lon <= 180):
                raise ValueError(f"{what}: lat/lon out of range")
            speed = d.get("speed_mps")
            trip.fixes.append(
                LabelledFix(
                    ts=_ms(d.get("ts"), what),
                    lat=lat,
                    lon=lon,
                    accuracy_m=float(d.get("accuracy_m", 20.0)),
                    speed_mps=float(speed) if isinstance(speed, (int, float)) and not isinstance(speed, bool) else None,
                )
            )
        elif kind == "stop":
            trip.stops.append((_ms(d.get("ts"), what), _num(d, "lat", what), _num(d, "lon", what)))
        elif kind == "end":
            trip.ended = _ms(d.get("ts"), what)
        else:
            raise ValueError(f"{what}: unknown type {kind!r}")
    assert trip is not None
    if len(trip.fixes) < 2:
        raise ValueError("a trip needs at least 2 fixes")
    trip.fixes.sort(key=lambda f: f.ts)
    trip.stops.sort()
    return trip


class LabelledTripStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def save(self, text: str, now: float | None = None) -> LabelledTrip:
        trip = parse_trip(text)
        now = time.time() if now is None else now
        day = datetime.fromtimestamp(trip.started or now, tz=timezone.utc).strftime("%Y%m%d")
        trip.name = f"{day}-{trip.label}-{secrets.token_hex(4)}"
        self.root.mkdir(parents=True, exist_ok=True)
        (self.root / f"{trip.name}.jsonl").write_text(text.rstrip("\n") + "\n", encoding="utf-8")
        return trip

    def list(self) -> list[dict]:
        out = []
        for f in sorted(self.root.glob("*.jsonl")):
            try:
                out.append(parse_trip(f.read_text(encoding="utf-8"), name=f.stem).summary())
            except ValueError:
                continue
        return out

    def path(self, trip_id: str) -> Path | None:
        if not _ID_RE.match(trip_id):
            return None
        p = self.root / f"{trip_id}.jsonl"
        return p if p.is_file() else None


def load_dir(folder: str | Path) -> list[LabelledTrip]:
    trips = []
    for f in sorted(Path(folder).glob("*.jsonl")):
        trips.append(parse_trip(f.read_text(encoding="utf-8"), name=f.stem))
    return trips
