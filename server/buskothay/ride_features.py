"""Ride detection v2: features of a stretch of movement, and the classifier.

The phone computes the same eight numbers (android/.../ride/RideFeatures.kt)
over the last few minutes of a candidate ride, and a small logistic
regression turns them into "probability this is a bus". The key signal is
how a bus moves: it stops often, and mostly at bus stops.

Keep this file and RideFeatures.kt identical: same features, same order,
same thresholds. ml/test_vectors.json checks both against each other.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from pathlib import Path

from .geo import haversine_m

FEATURE_NAMES = (
    "mean_speed",
    "std_speed",
    "p90_speed",
    "stopped_share",
    "stops_per_km",
    "bus_stop_share",
    "mean_stop_s",
    "accel_std",
)

STOP_SPEED_MPS = 0.7  # slower than this counts as stopped
MIN_STOP_S = 10.0  # a stop must last this long
NEAR_STOP_M = 50.0  # a stop this close to a bus stop is "at a bus stop"
MAX_STOP_S = 120.0  # cap long stops (jams) so they do not dominate


@dataclass(frozen=True)
class WindowFix:
    ts: float  # seconds
    lat: float
    lon: float
    speed: float | None  # m/s as reported by the phone, if any


def _std(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    m = sum(values) / len(values)
    return math.sqrt(sum((v - m) ** 2 for v in values) / len(values))


def compute_features(fixes: list[WindowFix], bus_stops: list[tuple[float, float]]) -> list[float]:
    """Eight numbers describing how the phone moved over the window."""
    if len(fixes) < 2:
        return [0.0, 0.0, 0.0, 1.0, 0.0, 0.5, 0.0, 0.0]
    speeds: list[float] = []
    distance = 0.0
    for i, f in enumerate(fixes):
        step = 0.0
        if i > 0:
            p = fixes[i - 1]
            step = haversine_m(p.lat, p.lon, f.lat, f.lon)
            distance += step
        if f.speed is not None:
            speeds.append(max(f.speed, 0.0))
        elif i > 0 and f.ts > fixes[i - 1].ts:
            speeds.append(step / (f.ts - fixes[i - 1].ts))
        else:
            speeds.append(0.0)

    mean_speed = sum(speeds) / len(speeds)
    std_speed = _std(speeds)
    ordered = sorted(speeds)
    p90 = ordered[int(0.9 * (len(ordered) - 1))]
    stopped_share = sum(1 for v in speeds if v < STOP_SPEED_MPS) / len(speeds)

    # stop events: runs of stopped fixes lasting at least MIN_STOP_S
    stops: list[tuple[float, float, float]] = []  # duration, lat, lon
    run_start = -1
    for i in range(len(fixes) + 1):
        stopped = i < len(fixes) and speeds[i] < STOP_SPEED_MPS
        if stopped and run_start < 0:
            run_start = i
        elif not stopped and run_start >= 0:
            run = fixes[run_start:i]
            duration = run[-1].ts - run[0].ts
            if duration >= MIN_STOP_S:
                lat = sum(f.lat for f in run) / len(run)
                lon = sum(f.lon for f in run) / len(run)
                stops.append((min(duration, MAX_STOP_S), lat, lon))
            run_start = -1

    km = max(distance / 1000.0, 0.2)
    stops_per_km = len(stops) / km
    if stops:
        at_bus_stop = sum(
            1
            for _, lat, lon in stops
            if any(haversine_m(lat, lon, slat, slon) <= NEAR_STOP_M for slat, slon in bus_stops)
        )
        bus_stop_share = at_bus_stop / len(stops)
        mean_stop_s = sum(d for d, _, _ in stops) / len(stops)
    else:
        bus_stop_share = 0.5  # no stops: no evidence either way
        mean_stop_s = 0.0

    accels = []
    for i in range(1, len(fixes)):
        dt = fixes[i].ts - fixes[i - 1].ts
        if dt > 0:
            accels.append((speeds[i] - speeds[i - 1]) / dt)
    return [
        mean_speed,
        std_speed,
        p90,
        stopped_share,
        stops_per_km,
        bus_stop_share,
        mean_stop_s,
        _std(accels),
    ]


@dataclass
class RideClassifier:
    """Standardise, then logistic regression. Loaded from ml/ride_model.json."""

    mean: list[float]
    scale: list[float]
    weights: list[float]
    bias: float
    threshold: float = 0.7
    window_s: float = 300.0
    votes: int = 6  # consecutive fixes (about 30 s) the classifier must agree

    @classmethod
    def from_dict(cls, d: dict) -> "RideClassifier":
        if list(d["features"]) != list(FEATURE_NAMES):
            raise ValueError("model features do not match FEATURE_NAMES")
        return cls(
            mean=[float(x) for x in d["mean"]],
            scale=[float(x) for x in d["scale"]],
            weights=[float(x) for x in d["weights"]],
            bias=float(d["bias"]),
            threshold=float(d.get("threshold", 0.7)),
            window_s=float(d.get("window_s", 300.0)),
            votes=int(d.get("votes", 6)),
        )

    @classmethod
    def load(cls, path: str | Path) -> "RideClassifier":
        return cls.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))

    def probability(self, features: list[float]) -> float:
        z = self.bias
        for x, m, s, w in zip(features, self.mean, self.scale, self.weights):
            z += w * (x - m) / (s if s > 0 else 1.0)
        z = max(-30.0, min(30.0, z))
        return 1.0 / (1.0 + math.exp(-z))


DEFAULT_MODEL = Path(__file__).resolve().parents[2] / "ml" / "ride_model.json"
