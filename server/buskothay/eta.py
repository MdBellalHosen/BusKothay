"""Arrival estimates.

Two estimators, so the evaluation can show what the learned model adds:

* **Baseline**: remaining distance along the route divided by the bus's
  recent average speed (never slower than a jam-speed floor).
* **Segment model**: the route is cut into 200 m bins; for every bin and
  hour of day the server learns the average *pace* (seconds per metre) from
  past trips. The estimate sums the learned pace over the remaining bins and
  blends it with live speed, trusting live speed most for the first few
  hundred metres.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field
from pathlib import Path

from .config import EtaParams


def hour_of_day(ts: float, tz_offset_h: float) -> int:
    return int(((ts / 3600.0) + tz_offset_h) % 24)


@dataclass
class SegmentPaceModel:
    """Average pace per (variant, 200 m bin, hour of day), learned online."""

    bin_m: float = 200.0
    # key "variant|bin|hour" -> [sum of pace * metres, metres observed]
    stats: dict[str, list[float]] = field(default_factory=dict)

    @staticmethod
    def _key(vkey: str, b: int, hour: int | None) -> str:
        return f"{vkey}|{b}|{'*' if hour is None else hour}"

    def observe(self, vkey: str, s0: float, s1: float, t0: float, t1: float, hour: int) -> None:
        """Record that the bus covered [s0, s1] in t1 - t0 seconds."""
        ds = s1 - s0
        dt = t1 - t0
        if ds < 5.0 or dt <= 0:
            return
        pace = dt / ds
        if pace > 10.0 or pace < 1 / 30.0:  # slower than 0.1 m/s or faster than 30 m/s: ignore
            return
        b0 = int(s0 // self.bin_m)
        b1 = int(s1 // self.bin_m)
        for b in range(b0, b1 + 1):
            lo = max(s0, b * self.bin_m)
            hi = min(s1, (b + 1) * self.bin_m)
            metres = hi - lo
            if metres <= 0:
                continue
            for h in (hour, None):
                acc = self.stats.setdefault(self._key(vkey, b, h), [0.0, 0.0])
                acc[0] += pace * metres
                acc[1] += metres

    def pace(self, vkey: str, b: int, hour: int, min_metres: float = 50.0) -> float | None:
        for h in (hour, None):
            acc = self.stats.get(self._key(vkey, b, h))
            if acc and acc[1] >= min_metres:
                return acc[0] / acc[1]
        return None

    def travel_time(self, vkey: str, s_from: float, s_to: float, hour: int) -> tuple[float, float]:
        """Learned seconds to cover [s_from, s_to] and the share of it covered by data."""
        if s_to <= s_from:
            return 0.0, 1.0
        total = 0.0
        covered = 0.0
        b0 = int(s_from // self.bin_m)
        b1 = int(s_to // self.bin_m)
        for b in range(b0, b1 + 1):
            lo = max(s_from, b * self.bin_m)
            hi = min(s_to, (b + 1) * self.bin_m)
            metres = hi - lo
            if metres <= 0:
                continue
            pace = self.pace(vkey, b, hour)
            if pace is not None:
                total += pace * metres
                covered += metres
        return total, covered / (s_to - s_from)

    # ------------------------------------------------------------- persistence
    def save(self, path: str | Path) -> None:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps({"bin_m": self.bin_m, "stats": self.stats}), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, path: str | Path) -> "SegmentPaceModel":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return cls(bin_m=float(data["bin_m"]), stats={k: list(v) for k, v in data["stats"].items()})

    @classmethod
    def load_or_new(cls, path: str | Path, bin_m: float = 200.0) -> "SegmentPaceModel":
        try:
            return cls.load(path)
        except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError):
            return cls(bin_m=bin_m)


@dataclass
class EtaEstimator:
    params: EtaParams = field(default_factory=EtaParams)
    model: SegmentPaceModel | None = None
    use_model: bool = True

    def baseline(self, remaining_m: float, avg_speed_mps: float) -> float:
        return remaining_m / max(avg_speed_mps, self.params.floor_speed_mps)

    def estimate(
        self,
        vkey: str,
        bus_s: float,
        avg_speed_mps: float,
        stop_s: float,
        hour: int,
    ) -> float | None:
        """Seconds until the bus reaches the stop, or None if it has passed."""
        remaining = stop_s - bus_s
        if remaining < -30.0:
            return None
        if remaining <= 0:
            return 0.0
        live = self.baseline(remaining, avg_speed_mps)
        eta = live
        if self.use_model and self.model is not None:
            learned, coverage = self.model.travel_time(vkey, bus_s, stop_s, hour)
            if coverage >= self.params.min_coverage:
                learned /= coverage  # scale up for bins with no data
                w = math.exp(-remaining / self.params.live_weight_scale_m)
                eta = w * live + (1 - w) * learned
        return min(eta, self.params.max_eta_s)
