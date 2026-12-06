"""Python copy of the phone's ride detector (android/.../ride/RideDetector.kt).

The app decides on the phone whether it is on a bus; this copy lets the same
rules be measured on recorded trips. Keep the two in step: same states, same
thresholds, same order of checks.

Version 1 is rules only. Version 2 adds the classifier from ride_features.py:
a candidate ride becomes a bus ride only when the classifier agrees.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

from .geo import DHAKA, LocalProjection, haversine_m
from .ride_features import RideClassifier, WindowFix, compute_features


class RideState(str, Enum):
    IDLE = "IDLE"
    CANDIDATE = "CANDIDATE"
    RIDING = "RIDING"


@dataclass
class RideParams:
    near_route_m: float = 40.0
    vehicle_speed_mps: float = 3.0
    walking_average_mps: float = 1.8
    confirm_after_s: float = 120.0
    confirm_min_distance_m: float = 300.0
    candidate_off_route_s: float = 30.0
    end_off_route_s: float = 90.0
    end_still_s: float = 600.0
    still_speed_mps: float = 0.7
    max_accuracy_m: float = 50.0


class _Line:
    def __init__(self, coords: list[tuple[float, float]], proj: LocalProjection) -> None:
        pts = [proj.to_xy(lat, lon) for lat, lon in coords]
        self.xs = [p[0] for p in pts]
        self.ys = [p[1] for p in pts]
        self.proj = proj

    def distance(self, lat: float, lon: float) -> float:
        x, y = self.proj.to_xy(lat, lon)
        best = float("inf")
        for i in range(len(self.xs) - 1):
            ax, ay = self.xs[i], self.ys[i]
            dx, dy = self.xs[i + 1] - ax, self.ys[i + 1] - ay
            l2 = dx * dx + dy * dy
            t = 0.0 if l2 <= 0 else min(max(((x - ax) * dx + (y - ay) * dy) / l2, 0.0), 1.0)
            d = ((ax + t * dx - x) ** 2 + (ay + t * dy - y) ** 2) ** 0.5
            best = min(best, d)
        return best


@dataclass
class RideDetector:
    route_lines: list[list[tuple[float, float]]]
    params: RideParams = field(default_factory=RideParams)
    proj: LocalProjection = DHAKA
    classifier: RideClassifier | None = None  # None = version 1 (rules only)
    bus_stops: list[tuple[float, float]] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._lines = [_Line(c, self.proj) for c in self.route_lines if len(c) >= 2]
        self.state = RideState.IDLE
        self._last: tuple[float, float, float] | None = None  # ts, lat, lon
        self._cand_start = 0.0
        self._cand_dist = 0.0
        self._last_near = 0.0
        self._last_moving = 0.0
        self._window: list[WindowFix] = []
        self._votes = 0
        self.last_probability: float | None = None

    def distance_to_route(self, lat: float, lon: float) -> float:
        return min((ln.distance(lat, lon) for ln in self._lines), default=float("inf"))

    def on_fix(self, ts: float, lat: float, lon: float, accuracy_m: float, speed_mps: float | None) -> RideState:
        p = self.params
        if accuracy_m > p.max_accuracy_m:
            return self.state
        prev = self._last
        if prev is not None and ts <= prev[0]:
            return self.state
        step = haversine_m(prev[1], prev[2], lat, lon) if prev else 0.0
        dt = ts - prev[0] if prev else 0.0
        speed = speed_mps if speed_mps is not None else (step / dt if dt > 0 else 0.0)
        self._last = (ts, lat, lon)

        tolerance = p.near_route_m + min(accuracy_m, 30.0)
        near = self.distance_to_route(lat, lon) <= tolerance
        if near:
            self._last_near = ts
        if speed >= p.still_speed_mps:
            self._last_moving = ts
        if self.classifier is not None and self.state != RideState.RIDING:
            self._window.append(WindowFix(ts, lat, lon, speed_mps))
            while self._window and ts - self._window[0].ts > self.classifier.window_s:
                del self._window[0]

        if self.state == RideState.IDLE:
            if near and speed >= p.vehicle_speed_mps:
                self.state = RideState.CANDIDATE
                self._cand_start = ts
                self._cand_dist = 0.0
                self._last_moving = ts
        elif self.state == RideState.CANDIDATE:
            if near:
                self._cand_dist += step
            elapsed = ts - self._cand_start
            average = self._cand_dist / elapsed if elapsed > 0 else 0.0
            if ts - self._last_near > p.candidate_off_route_s:
                self.state = RideState.IDLE
            elif elapsed >= p.confirm_after_s and average < p.walking_average_mps:
                self.state = RideState.IDLE
            elif elapsed >= p.confirm_after_s and self._cand_dist >= p.confirm_min_distance_m:
                if self._classifier_agrees():
                    self.state = RideState.RIDING
        else:
            if ts - self._last_near > p.end_off_route_s:
                self.state = RideState.IDLE
            elif ts - self._last_moving > p.end_still_s:
                self.state = RideState.IDLE
        if self.state == RideState.IDLE:
            self._window.clear()
            self._votes = 0
        return self.state

    def _classifier_agrees(self) -> bool:
        """True once the classifier has said "bus" for `votes` fixes in a row."""
        if self.classifier is None:
            return True
        prob = self.classifier.probability(compute_features(self._window, self.bus_stops))
        self.last_probability = prob
        self._votes = self._votes + 1 if prob >= self.classifier.threshold else 0
        return self._votes >= self.classifier.votes
