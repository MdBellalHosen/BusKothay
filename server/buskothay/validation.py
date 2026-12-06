"""First line of defence: drop pings that are broken, spoofed or impossible."""

from __future__ import annotations

from dataclasses import dataclass, field

from .config import ValidationParams
from .geo import haversine_m
from .models import Ping


@dataclass(slots=True)
class _DeviceState:
    last_ts: float | None = None
    last_lat: float = 0.0
    last_lon: float = 0.0
    jump_ts: float | None = None
    jump_lat: float = 0.0
    jump_lon: float = 0.0
    jump_count: int = 0


@dataclass(frozen=True, slots=True)
class Verdict:
    ok: bool
    reason: str | None = None


OK = Verdict(True)


@dataclass
class Validator:
    params: ValidationParams = field(default_factory=ValidationParams)
    _devices: dict[str, _DeviceState] = field(default_factory=dict)

    def check(self, ping: Ping, now: float) -> Verdict:
        p = self.params
        if ping.is_mock:
            return Verdict(False, "mock_location")
        if not (p.min_lat <= ping.lat <= p.max_lat and p.min_lon <= ping.lon <= p.max_lon):
            return Verdict(False, "outside_area")
        if ping.accuracy_m < 0 or ping.accuracy_m > p.max_accuracy_m:
            return Verdict(False, "low_accuracy")
        if ping.speed_mps is not None and ping.speed_mps > p.max_reported_speed_mps:
            return Verdict(False, "too_fast")
        if ping.ts > now + p.max_future_s:
            return Verdict(False, "future_timestamp")
        if ping.ts < now - p.max_age_s:
            return Verdict(False, "stale_timestamp")

        st = self._devices.setdefault(ping.device_id, _DeviceState())
        if st.last_ts is None:
            self._accept(st, ping)
            return OK
        dt = ping.ts - st.last_ts
        if dt <= 0:
            return Verdict(False, "out_of_order")
        if dt < p.min_interval_s:
            return Verdict(False, "rate_limited")

        dist = haversine_m(st.last_lat, st.last_lon, ping.lat, ping.lon)
        if dist / dt <= p.max_implied_speed_mps:
            self._accept(st, ping)
            return OK

        # Looks like a jump. One bad fix is dropped, but several fixes that
        # agree with each other mean the phone really is somewhere else
        # (for example after a long tunnel or a GPS cold start).
        if st.jump_ts is not None and ping.ts > st.jump_ts:
            jdist = haversine_m(st.jump_lat, st.jump_lon, ping.lat, ping.lon)
            consistent = jdist / (ping.ts - st.jump_ts) <= p.max_implied_speed_mps
        else:
            consistent = False
        st.jump_count = st.jump_count + 1 if consistent else 1
        st.jump_ts, st.jump_lat, st.jump_lon = ping.ts, ping.lat, ping.lon
        if st.jump_count >= p.jump_reset_count:
            self._accept(st, ping)
            return OK
        return Verdict(False, "jump")

    @staticmethod
    def _accept(st: _DeviceState, ping: Ping) -> None:
        st.last_ts, st.last_lat, st.last_lon = ping.ts, ping.lat, ping.lon
        st.jump_ts = None
        st.jump_count = 0

    def forget(self, device_id: str) -> None:
        self._devices.pop(device_id, None)

    def expire(self, now: float, idle_s: float = 900.0) -> None:
        stale = [d for d, st in self._devices.items() if st.last_ts is not None and now - st.last_ts > idle_s]
        for d in stale:
            del self._devices[d]
