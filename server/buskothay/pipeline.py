"""The whole server-side flow for one ping: validate, match, fuse, learn.

The pipeline is synchronous and keeps all live state in memory, so a single
process can run it inside the API's event loop, and the simulator can run it
directly for evaluation.
"""

from __future__ import annotations

import time
from collections import Counter
from dataclasses import dataclass

from .config import Params
from .eta import EtaEstimator, SegmentPaceModel, hour_of_day
from .fusion import BusView, Fusion
from .matching import MatchResult, RouteMatcher
from .models import Ping
from .routes import RouteNetwork
from .trips import JsonlTripStore, TripRecorder
from .validation import Validator

LEARN_STEP_M = 100.0  # learn pace over stretches of at least this length
PASSED_TOLERANCE_M = 30.0  # a bus this little past you is "here now", not gone


@dataclass(frozen=True)
class IngestResult:
    accepted: bool
    reason: str | None = None
    match: MatchResult | None = None

    def to_ack(self) -> dict:
        ack: dict = {"ok": self.accepted}
        if self.reason:
            ack["reason"] = self.reason
        m = self.match
        if m is not None:
            ack["on_route"] = m.on_network
            if m.on_network and m.best:
                route_id, direction = m.best.split(":")
                ack["route_id"] = route_id
                ack["direction"] = int(direction)
                ack["confirmed"] = m.confirmed
        return ack


class Pipeline:
    def __init__(
        self,
        network: RouteNetwork,
        params: Params | None = None,
        pace_model: SegmentPaceModel | None = None,
        trip_store: JsonlTripStore | None = None,
        tz_offset_h: float = 6.0,
        learn: bool = True,
    ) -> None:
        self.network = network
        self.params = params or Params()
        self.tz_offset_h = tz_offset_h
        self.learn = learn
        self.validator = Validator(self.params.validation)
        self.matcher = RouteMatcher(network, self.params.matching)
        self.fusion = Fusion(network, self.params.fusion)
        self.pace_model = pace_model if pace_model is not None else SegmentPaceModel(self.params.eta.bin_m)
        self.eta = EtaEstimator(self.params.eta, self.pace_model)
        self.trips = TripRecorder(trip_store, self.params.trim_trip_ends_m)
        self.trust: dict[str, float] = {}
        self.counters: Counter[str] = Counter()
        self._learn_anchor: dict[str, tuple[str, float, float]] = {}  # device -> (variant, s, t)
        self._last_seen: dict[str, float] = {}

    # ------------------------------------------------------------------ ingest
    def ingest(self, ping: Ping, now: float | None = None) -> IngestResult:
        now = time.time() if now is None else now
        self.counters["received"] += 1
        verdict = self.validator.check(ping, now)
        if not verdict.ok:
            self.counters[f"dropped_{verdict.reason}"] += 1
            self._adjust_trust(ping.device_id, -self.params.trust.loss_per_drop)
            return IngestResult(False, verdict.reason)

        self.counters["accepted"] += 1
        dev = ping.device_id
        self._last_seen[dev] = now
        match = self.matcher.update(dev, ping.ts, ping.lat, ping.lon, ping.accuracy_m, ping.route_id)
        if match.new_trip:
            self._end_trip(dev)
        if not match.on_network:
            self.counters["off_route"] += 1
            self.fusion.remove_rider(dev)
            self._learn_anchor.pop(dev, None)
            return IngestResult(True, None, match)

        weight = self.trust.setdefault(dev, self.params.trust.initial)
        if match.confirmed or match.pings_on_route >= 2:
            # A single fix is never shown on the map: it could be a stray point.
            observations = {k: (match.positions[k], match.confirmed) for k, _ in match.candidates}
            self.fusion.update_rider(dev, observations, ping.ts, weight)

        if match.confirmed and match.best is not None:
            self.counters["matched_confirmed"] += 1
            self._adjust_trust(dev, self.params.trust.gain_per_confirmed_ping)
            s = match.positions[match.best]
            self.trips.add(dev, match.best, ping.ts, ping.lat, ping.lon, s)
            self._learn(dev, match.best, s, ping.ts)
        else:
            self.counters["matched_ambiguous"] += 1
        return IngestResult(True, None, match)

    def _learn(self, dev: str, vkey: str, s: float, t: float) -> None:
        anchor = self._learn_anchor.get(dev)
        if anchor is None or anchor[0] != vkey or s < anchor[1]:
            self._learn_anchor[dev] = (vkey, s, t)
            return
        if s - anchor[1] >= LEARN_STEP_M:
            if self.learn:
                self.pace_model.observe(vkey, anchor[1], s, anchor[2], t, hour_of_day(t, self.tz_offset_h))
            self._learn_anchor[dev] = (vkey, s, t)

    def _adjust_trust(self, dev: str, delta: float) -> None:
        tp = self.params.trust
        value = self.trust.get(dev, tp.initial) + delta
        self.trust[dev] = min(1.0, max(tp.minimum, value))

    def _end_trip(self, dev: str) -> None:
        self.trips.finish(dev)
        self.fusion.remove_rider(dev)
        self._learn_anchor.pop(dev, None)

    # -------------------------------------------------------------------- tick
    def tick(self, now: float | None = None) -> None:
        """Expire old state; call every second or two."""
        now = time.time() if now is None else now
        for dev in self.matcher.expire(now):
            self._end_trip(dev)
        self.fusion.tick(now)
        self.validator.expire(now)
        for dev in [d for d, seen in self._last_seen.items() if now - seen > 86400]:
            del self._last_seen[dev]
            self.trust.pop(dev, None)

    # ------------------------------------------------------------------- views
    def bus_views(self, now: float | None = None) -> dict[str, list[BusView]]:
        now = time.time() if now is None else now
        return self.fusion.views(now)

    def route_snapshot(self, route_id: str, now: float | None = None, views: dict[str, list[BusView]] | None = None) -> dict:
        now = time.time() if now is None else now
        views = views if views is not None else self.bus_views(now)
        route = self.network.routes[route_id]
        buses = []
        for variant in route.variants:
            for v in views.get(variant.key, []):
                item = v.to_public()
                nxt = variant.next_stop(v.s)
                if nxt is not None:
                    eta = self.eta.estimate(
                        variant.key, v.s, v.avg_speed_mps, nxt.s, hour_of_day(now, self.tz_offset_h)
                    )
                    item["next_stop_eta_s"] = None if eta is None else round(eta)
                buses.append(item)
        return {"type": "buses", "route_id": route_id, "ts": round(now, 1), "buses": buses}

    def stop_etas(self, stop_id: str, now: float | None = None, views: dict[str, list[BusView]] | None = None) -> list[dict]:
        now = time.time() if now is None else now
        views = views if views is not None else self.bus_views(now)
        hour = hour_of_day(now, self.tz_offset_h)
        out = []
        for variant, stop_s in self.network.variants_serving(stop_id):
            for v in views.get(variant.key, []):
                eta = self.eta.estimate(variant.key, v.s, v.avg_speed_mps, stop_s, hour)
                if eta is None:
                    continue
                out.append(
                    {
                        "route_id": variant.route_id,
                        "direction": variant.direction,
                        "bus_id": v.id,
                        "eta_s": round(eta),
                        "distance_m": round(max(stop_s - v.s, 0.0)),
                        "confirmed": v.confirmed,
                        "age_s": round(v.age_s, 1),
                    }
                )
        out.sort(key=lambda e: e["eta_s"])
        return out

    def etas_to_point(
        self,
        lat: float,
        lon: float,
        routes: list[tuple[str, float]],
        now: float | None = None,
        views: dict[str, list[BusView]] | None = None,
        max_buses: int = 3,
    ) -> list[dict]:
        """Arrival times of live buses at a place, for "where is my bus" and "near me".

        ``routes`` is a list of (route id, walking distance to the route). The
        place is put on each direction of each route; every bus behind it on
        that direction gets an arrival estimate. Buses that already passed are
        left out.
        """
        now = time.time() if now is None else now
        views = views if views is not None else self.bus_views(now)
        hour = hour_of_day(now, self.tz_offset_h)
        x, y = self.network.proj.to_xy(lat, lon)
        out = []
        for route_id, walk_m in routes:
            route = self.network.routes[route_id]
            item = route.to_summary()
            item["walk_m"] = round(walk_m)
            item["live_buses"] = sum(len(views.get(v.key, [])) for v in route.variants)
            dirs = []
            for variant in route.variants:
                s_here = variant.project(x, y).s
                towards = variant.stops[-1].stop if variant.stops else None
                buses = []
                for v in views.get(variant.key, []):
                    if v.riders == 0:
                        continue  # nobody is sharing from it any more: no arrival time from a guess
                    gap = s_here - v.s
                    if gap < -PASSED_TOLERANCE_M:
                        continue  # already went by
                    eta = 0.0 if gap <= 0 else self.eta.estimate(variant.key, v.s, v.avg_speed_mps, s_here, hour)
                    if eta is None:
                        continue
                    buses.append(
                        {
                            "bus_id": v.id,
                            "eta_s": round(eta),
                            "distance_m": round(max(gap, 0.0)),
                            "lat": round(v.lat, 6),
                            "lon": round(v.lon, 6),
                            "riders": v.riders,
                            "confirmed": v.confirmed,
                            "age_s": round(v.age_s, 1),
                        }
                    )
                buses.sort(key=lambda b: b["eta_s"])
                live_here = len(views.get(variant.key, []))
                lat_on, lon_on = variant.latlon_at(s_here)
                dirs.append(
                    {
                        "direction": variant.direction,
                        "towards": towards.name if towards else None,
                        "towards_bn": towards.name_bn if towards else None,
                        "s_m": round(s_here),
                        "board_lat": round(lat_on, 6),
                        "board_lon": round(lon_on, 6),
                        "buses": buses[:max_buses],
                        "live": live_here,
                    }
                )
            item["directions"] = dirs
            soonest = [d["buses"][0]["eta_s"] for d in dirs if d["buses"]]
            item["next_eta_s"] = min(soonest) if soonest else None
            out.append(item)
        return out

    def stats(self) -> dict:
        return {
            "active_devices": len(self.matcher),
            "buses": self.fusion.bus_count(),
            "open_trips": self.trips.open_count(),
            "stored_trips": self.trips.stored,
            "counters": dict(self.counters),
        }
