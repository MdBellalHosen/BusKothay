"""Anonymised trip storage, used to train the arrival model.

Privacy rules from the PRD, enforced here:

* no device ID is written; each stored trip gets a fresh random ID,
* the first and last 200 m of every trip are cut off, so a stored trip never
  shows where someone got on or off,
* files older than the retention period (30 days by default) are deleted.
"""

from __future__ import annotations

import json
import secrets
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from .geo import haversine_m


@dataclass
class _OpenTrip:
    variant_key: str
    points: list[tuple[float, float, float, float]] = field(default_factory=list)  # t, lat, lon, s


def trim_ends(points: list[tuple[float, float, float, float]], trim_m: float) -> list[tuple[float, float, float, float]]:
    """Drop points within trim_m (path distance) of either end of the trip."""
    if len(points) < 3 or trim_m <= 0:
        return [] if trim_m > 0 else list(points)
    cum = [0.0]
    for a, b in zip(points, points[1:]):
        cum.append(cum[-1] + haversine_m(a[1], a[2], b[1], b[2]))
    total = cum[-1]
    if total <= 2 * trim_m:
        return []
    return [p for p, c in zip(points, cum) if trim_m <= c <= total - trim_m]


class JsonlTripStore:
    def __init__(self, root: str | Path) -> None:
        self.root = Path(root)

    def write(self, record: dict) -> None:
        day = datetime.fromtimestamp(record["start"], tz=timezone.utc).strftime("%Y-%m-%d")
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / f"{day}.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, separators=(",", ":")) + "\n")

    def read_all(self) -> list[dict]:
        out = []
        for f in sorted(self.root.glob("*.jsonl")):
            with f.open(encoding="utf-8") as fh:
                out.extend(json.loads(line) for line in fh if line.strip())
        return out

    def cleanup(self, retention_days: int, now: float | None = None) -> int:
        now = time.time() if now is None else now
        cutoff = datetime.fromtimestamp(now - retention_days * 86400, tz=timezone.utc).strftime("%Y-%m-%d")
        removed = 0
        for f in self.root.glob("*.jsonl"):
            if f.stem < cutoff:
                f.unlink()
                removed += 1
        return removed


class TripRecorder:
    """Collects confirmed, matched positions per phone and stores finished trips."""

    def __init__(self, store: JsonlTripStore | None, trim_m: float = 200.0, min_points: int = 10) -> None:
        self.store = store
        self.trim_m = trim_m
        self.min_points = min_points
        self._open: dict[str, _OpenTrip] = {}
        self.stored = 0

    def add(self, device_id: str, variant_key: str, t: float, lat: float, lon: float, s: float) -> None:
        trip = self._open.get(device_id)
        if trip is not None and trip.variant_key != variant_key:
            self.finish(device_id)
            trip = None
        if trip is None:
            trip = self._open[device_id] = _OpenTrip(variant_key)
        trip.points.append((t, lat, lon, s))

    def finish(self, device_id: str) -> dict | None:
        trip = self._open.pop(device_id, None)
        if trip is None:
            return None
        pts = trim_ends(trip.points, self.trim_m)
        if len(pts) < self.min_points:
            return None
        route_id, direction = trip.variant_key.split(":")
        record = {
            "trip_id": secrets.token_hex(6),
            "route_id": route_id,
            "direction": int(direction),
            "start": round(pts[0][0], 1),
            "end": round(pts[-1][0], 1),
            "points": [[round(t, 1), round(lat, 5), round(lon, 5), round(s, 1)] for t, lat, lon, s in pts],
        }
        if self.store is not None:
            self.store.write(record)
        self.stored += 1
        return record

    def finish_all(self) -> None:
        for dev in list(self._open):
            self.finish(dev)

    def open_count(self) -> int:
        return len(self._open)
