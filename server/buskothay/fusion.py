"""Rider fusion: turn many riders' positions into one position per bus.

Riders on the same route variant who are close together along the route and
moving at a similar speed are taken to be on the same bus. Each bus position
is the trust-weighted median of its riders, so one bad phone cannot drag the
bus away. Two buses that travel together for a while (two riders who boarded
at different stops of the same bus) are merged.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from .config import FusionParams
from .routes import RouteNetwork


def weighted_median(values: list[float], weights: list[float]) -> float:
    pairs = sorted(zip(values, weights))
    total = sum(w for _, w in pairs)
    if total <= 0:
        return pairs[len(pairs) // 2][0]
    acc = 0.0
    for v, w in pairs:
        acc += w
        if acc >= total / 2:
            return v
    return pairs[-1][0]


def _median(values: list[float]) -> float:
    vs = sorted(values)
    n = len(vs)
    mid = n // 2
    return vs[mid] if n % 2 else 0.5 * (vs[mid - 1] + vs[mid])


@dataclass(slots=True)
class Member:
    device_id: str
    s: float
    t: float
    speed: float | None
    weight: float
    confirmed: bool


@dataclass
class Bus:
    id: str
    variant_key: str
    s: float
    t: float
    speed: float = 0.0
    avg_speed: float | None = None
    # Bias-corrected moving average of speed: without the correction, an
    # average started at 0 needs many minutes to reach the real speed, and
    # every new bus got far too long arrival times.
    # Starts as a typical city speed worth a few minutes of data, so a bus
    # that is first seen waiting at a stop does not look stuck; real
    # measurements take over as the prior fades.
    avg_acc: float = 0.3 * 4.5
    avg_wsum: float = 0.3
    created: float = 0.0
    confirmed: bool = False
    ever_confirmed: bool = False
    members: dict[str, Member] = field(default_factory=dict)

    def s_at(self, t: float, max_extrapolation_s: float) -> float:
        dt = min(max(t - self.t, 0.0), max_extrapolation_s)
        return self.s + self.speed * dt


TYPICAL_BUS_SPEED_MPS = 4.5  # ~16 km/h with stops: until a new bus's own speed is known
LEAVE_SLACK_MPS = 3.0  # extra leave distance per second since the bus was last updated


@dataclass(frozen=True)
class BusView:
    id: str
    route_id: str
    direction: int
    variant_key: str
    s: float
    lat: float
    lon: float
    speed_mps: float
    avg_speed_mps: float
    riders: int
    confirmed: bool
    age_s: float
    next_stop_id: str | None
    member_ids: tuple[str, ...]

    def to_public(self) -> dict:
        return {
            "id": self.id,
            "route_id": self.route_id,
            "direction": self.direction,
            "lat": round(self.lat, 6),
            "lon": round(self.lon, 6),
            "s_m": round(self.s, 1),
            "speed_kmh": round(self.speed_mps * 3.6, 1),
            "riders": self.riders,
            "confirmed": self.confirmed,
            "age_s": round(self.age_s, 1),
            "next_stop_id": self.next_stop_id,
        }


class Fusion:
    def __init__(self, network: RouteNetwork, params: FusionParams | None = None) -> None:
        self.network = network
        self.p = params or FusionParams()
        self.buses: dict[str, dict[str, Bus]] = {k: {} for k in network.variants}
        self._assign: dict[str, dict[str, str]] = {}  # device -> {variant: bus id}
        self._rider_motion: dict[tuple[str, str], tuple[float, float, float | None]] = {}
        self._close_since: dict[tuple[str, str], float] = {}
        self._seq = itertools.count(1)

    # ------------------------------------------------------------------ riders
    def update_rider(
        self,
        device_id: str,
        observations: dict[str, tuple[float, bool]],
        t: float,
        weight: float,
    ) -> None:
        """Record where a rider is on each candidate variant.

        ``observations`` maps variant key -> (distance along variant, confirmed).
        Variants the rider was on before but that are missing now are left.
        """
        current = self._assign.get(device_id, {})
        for vkey in list(current):
            if vkey not in observations:
                self._leave(device_id, vkey)
        for vkey, (s, confirmed) in observations.items():
            self._observe(device_id, vkey, s, t, weight, confirmed)

    def remove_rider(self, device_id: str) -> None:
        for vkey in list(self._assign.get(device_id, {})):
            self._leave(device_id, vkey)
        self._assign.pop(device_id, None)

    def _observe(self, device_id: str, vkey: str, s: float, t: float, weight: float, confirmed: bool) -> None:
        p = self.p
        prev = self._rider_motion.get((device_id, vkey))
        speed: float | None = None
        if prev is not None and t > prev[1]:
            inst = max((s - prev[0]) / (t - prev[1]), 0.0)
            speed = inst if prev[2] is None else (1 - p.speed_smoothing) * prev[2] + p.speed_smoothing * inst
        self._rider_motion[(device_id, vkey)] = (s, t, speed)

        buses = self.buses[vkey]
        assigned = self._assign.setdefault(device_id, {})
        bus = buses.get(assigned.get(vkey, ""))
        # How far a rider may be from where the bus should be grows with the time
        # since the bus was last seen: a bus can stop or speed up in between.
        tolerance = p.leave_distance_m + LEAVE_SLACK_MPS * max(t - bus.t, 0.0) if bus is not None else 0.0
        if bus is not None and abs(bus.s_at(t, p.max_extrapolation_s) - s) > tolerance:
            self._remove_member(bus, device_id)
            bus = None
        if bus is None:
            bus = self._find_bus(vkey, s, t, speed) or self._new_bus(vkey, s, t)
            assigned[vkey] = bus.id
        bus.members[device_id] = Member(device_id, s, t, speed, weight, confirmed)
        self._refresh(bus, t)

    def _leave(self, device_id: str, vkey: str) -> None:
        bus_id = self._assign.get(device_id, {}).pop(vkey, None)
        self._rider_motion.pop((device_id, vkey), None)
        bus = self.buses[vkey].get(bus_id) if bus_id else None
        if bus is not None:
            self._remove_member(bus, device_id)

    def _remove_member(self, bus: Bus, device_id: str) -> None:
        bus.members.pop(device_id, None)
        if not bus.members and not bus.ever_confirmed:
            # A bus that only ever existed as a guess disappears at once.
            self.buses[bus.variant_key].pop(bus.id, None)

    # ------------------------------------------------------------------- buses
    def _find_bus(self, vkey: str, s: float, t: float, speed: float | None) -> Bus | None:
        p = self.p
        best: Bus | None = None
        best_d = p.join_distance_m
        for bus in self.buses[vkey].values():
            d = abs(bus.s_at(t, p.max_extrapolation_s) - s)
            if d > best_d:
                continue
            if speed is not None and bus.speed > 1.0 and speed > 1.0 and abs(bus.speed - speed) > p.join_speed_diff_mps:
                continue
            best, best_d = bus, d
        return best

    def _new_bus(self, vkey: str, s: float, t: float) -> Bus:
        bus_id = f"{vkey.replace(':', '-')}-{next(self._seq):04d}"
        bus = Bus(id=bus_id, variant_key=vkey, s=s, t=t, created=t)
        self.buses[vkey][bus_id] = bus
        return bus

    def _refresh(self, bus: Bus, now: float) -> None:
        p = self.p
        active = [m for m in bus.members.values() if now - m.t <= p.member_active_s]
        if not active:
            return
        t_ref = max(m.t for m in active)
        values = [m.s + (m.speed or 0.0) * min(t_ref - m.t, p.max_extrapolation_s) for m in active]
        new_s = weighted_median(values, [m.weight for m in active])
        speeds = [m.speed for m in active if m.speed is not None]
        measured = True
        if speeds:
            inst_speed = _median(speeds)
        elif t_ref > bus.t:
            inst_speed = max((new_s - bus.s) / (t_ref - bus.t), 0.0)
        else:
            inst_speed = bus.speed
            measured = False  # nothing new to learn the speed from
        bus.speed = inst_speed
        if measured and (t_ref > bus.t or bus.avg_speed is None):
            a = p.avg_speed_smoothing
            bus.avg_acc = (1 - a) * bus.avg_acc + a * inst_speed
            bus.avg_wsum = (1 - a) * bus.avg_wsum + a
            bus.avg_speed = bus.avg_acc / bus.avg_wsum
        bus.s = new_s
        bus.t = max(bus.t, t_ref)
        bus.confirmed = any(m.confirmed for m in active)
        bus.ever_confirmed = bus.ever_confirmed or bus.confirmed

    def _merge(self, keep: Bus, drop: Bus, now: float) -> None:
        for dev, m in drop.members.items():
            keep.members[dev] = m
            self._assign.setdefault(dev, {})[keep.variant_key] = keep.id
        keep.ever_confirmed = keep.ever_confirmed or drop.ever_confirmed
        self.buses[drop.variant_key].pop(drop.id, None)
        self._refresh(keep, now)

    # -------------------------------------------------------------------- tick
    def tick(self, now: float) -> None:
        p = self.p
        for vkey, buses in self.buses.items():
            for bus in list(buses.values()):
                for dev, m in list(bus.members.items()):
                    if now - m.t > p.member_timeout_s:
                        del bus.members[dev]
                        if self._assign.get(dev, {}).get(vkey) == bus.id:
                            del self._assign[dev][vkey]
                            self._rider_motion.pop((dev, vkey), None)
                if bus.members:
                    self._refresh(bus, now)
                elif not bus.ever_confirmed or now - bus.t > p.bus_timeout_s:
                    del buses[bus.id]
            self._merge_close(vkey, now)
        live = {b.id for bs in self.buses.values() for b in bs.values()}
        for pair in [k for k in self._close_since if k[0] not in live or k[1] not in live]:
            del self._close_since[pair]

    def _merge_close(self, vkey: str, now: float) -> None:
        p = self.p
        ordered = sorted(self.buses[vkey].values(), key=lambda b: b.s_at(now, p.max_extrapolation_s))
        i = 0
        while i < len(ordered) - 1:
            a, b = ordered[i], ordered[i + 1]
            key = (min(a.id, b.id), max(a.id, b.id))
            close = (
                abs(a.s_at(now, p.max_extrapolation_s) - b.s_at(now, p.max_extrapolation_s)) <= p.merge_distance_m
                and abs(a.speed - b.speed) <= p.merge_speed_diff_mps
                and a.members
                and b.members
            )
            if not close:
                self._close_since.pop(key, None)
                i += 1
                continue
            since = self._close_since.setdefault(key, now)
            if now - since >= p.merge_after_s:
                keep, drop = (a, b) if a.created <= b.created else (b, a)
                self._merge(keep, drop, now)
                self._close_since.pop(key, None)
                ordered.remove(drop)
                continue
            i += 1

    # ---------------------------------------------------------------- snapshot
    def views(self, now: float) -> dict[str, list[BusView]]:
        p = self.p
        out: dict[str, list[BusView]] = {}
        for vkey, buses in self.buses.items():
            variant = self.network.variants[vkey]
            views = []
            for bus in buses.values():
                s = min(max(bus.s_at(now, p.max_extrapolation_s), 0.0), variant.length)
                lat, lon = variant.latlon_at(s)
                nxt = variant.next_stop(s)
                active = [m for m in bus.members.values() if now - m.t <= p.member_active_s]
                views.append(
                    BusView(
                        id=bus.id,
                        route_id=variant.route_id,
                        direction=variant.direction,
                        variant_key=vkey,
                        s=s,
                        lat=lat,
                        lon=lon,
                        speed_mps=bus.speed,
                        avg_speed_mps=bus.avg_speed if bus.avg_speed is not None else TYPICAL_BUS_SPEED_MPS,
                        riders=len(active),
                        confirmed=bus.confirmed,
                        age_s=max(now - bus.t, 0.0),
                        next_stop_id=nxt.stop.id if nxt else None,
                        member_ids=tuple(bus.members),
                    )
                )
            views.sort(key=lambda v: v.s)
            out[vkey] = views
        return out

    def bus_count(self) -> int:
        return sum(len(b) for b in self.buses.values())
