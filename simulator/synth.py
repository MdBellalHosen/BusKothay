"""Synthetic buses, riders and fake devices on the sample routes.

Buses follow a simple kinematic model: they accelerate to a cruise speed,
slow down in congested zones around busy stops, dwell at every stop and at
random jams/signals. Riders board and alight at stops; their phones start
sharing after a ride-detection delay and send a noisy GPS fix every 5 s.
Everything is seeded, so a scenario is reproducible.
"""

from __future__ import annotations

import bisect
import math
import random
from dataclasses import dataclass, field

from buskothay.models import Ping
from buskothay.routes import RouteNetwork, RouteVariant

# Busy junctions where buses always crawl (factor applied to cruise speed).
CONGESTED_STOPS = {
    "farmgate": 0.30,
    "shahbag": 0.35,
    "bijoy-sarani": 0.40,
    "mohakhali": 0.40,
    "karwan-bazar": 0.45,
    "gulistan": 0.40,
}
CONGESTION_RADIUS_M = 350.0
ACCEL = 0.8  # m/s^2
DECEL = 1.2  # m/s^2


@dataclass
class BusRun:
    id: str
    variant_key: str
    times: list[float]
    s: list[float]

    @property
    def start(self) -> float:
        return self.times[0]

    @property
    def end(self) -> float:
        return self.times[-1]

    def s_at(self, t: float) -> float | None:
        if t < self.times[0] or t > self.times[-1]:
            return None
        i = bisect.bisect_right(self.times, t) - 1
        if i >= len(self.times) - 1:
            return self.s[-1]
        t0, t1 = self.times[i], self.times[i + 1]
        f = (t - t0) / (t1 - t0) if t1 > t0 else 0.0
        return self.s[i] + f * (self.s[i + 1] - self.s[i])

    def arrival_time(self, s_target: float) -> float | None:
        i = bisect.bisect_left(self.s, s_target)
        if i >= len(self.s):
            return None
        return self.times[i]


@dataclass
class RiderTruth:
    device_id: str
    bus_id: str
    variant_key: str
    share_start: float
    share_end: float


@dataclass
class Scenario:
    network: RouteNetwork
    runs: dict[str, BusRun]
    riders: dict[str, RiderTruth]
    fake_devices: set[str]
    pings: list[Ping]
    start: float
    end: float
    seed: int
    notes: dict = field(default_factory=dict)


def _congestion_factor(variant: RouteVariant, s: float) -> float:
    f = 1.0
    for st in variant.stops:
        factor = CONGESTED_STOPS.get(st.stop.id)
        if factor is not None and abs(st.s - s) <= CONGESTION_RADIUS_M:
            f = min(f, factor)
    return f


def simulate_run(variant: RouteVariant, bus_id: str, start_t: float, rng: random.Random) -> BusRun:
    cruise = rng.uniform(6.0, 10.0)  # 22-36 km/h between jams
    events: list[tuple[float, float]] = []
    for st in variant.stops[1:]:
        events.append((st.s, rng.uniform(15.0, 50.0)))  # dwell at stops
    s_jam = 0.0
    while True:
        s_jam += rng.expovariate(1 / 1200.0)  # a signal or jam every ~1.2 km
        if s_jam >= variant.length - 50:
            break
        events.append((s_jam, rng.uniform(10.0, 60.0)))
    events.sort()

    t = start_t
    s = 0.0
    v = 0.0
    times = [t]
    ss = [s]
    # initial dwell at the first stop
    for _ in range(int(rng.uniform(20.0, 60.0))):
        t += 1.0
        times.append(t)
        ss.append(s)
    ei = 0
    while s < variant.length - 0.5:
        target = cruise * _congestion_factor(variant, s)
        if ei < len(events):
            ev_s, dwell = events[ei]
            gap = ev_s - s
            if gap <= max(v * v / (2 * DECEL), 1.5):
                if gap <= 3.0 or v <= 1.0:
                    s = max(s, ev_s)
                    v = 0.0
                    for _ in range(int(dwell)):
                        t += 1.0
                        times.append(t)
                        ss.append(s)
                    ei += 1
                    continue
                v = max(v - DECEL, 1.0)
            elif v < target:
                v = min(v + ACCEL, target)
            else:
                v = max(v - DECEL, target)
        elif v < target:
            v = min(v + ACCEL, target)
        else:
            v = max(v - DECEL, target)
        s = min(s + v, variant.length)
        t += 1.0
        times.append(t)
        ss.append(s)
    return BusRun(id=bus_id, variant_key=variant.key, times=times, s=ss)


def _noisy_fix(variant: RouteVariant, s: float, sigma: float, rng: random.Random) -> tuple[float, float]:
    x, y = variant.point_at(s)
    x += rng.gauss(0.0, sigma)
    y += rng.gauss(0.0, sigma)
    if rng.random() < 0.01:  # multipath outlier
        ang = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(80.0, 200.0)
        x += r * math.cos(ang)
        y += r * math.sin(ang)
    return variant.proj.to_latlon(x, y)


def _device_id(rng: random.Random, prefix: str = "sim") -> str:
    return f"{prefix}-{rng.getrandbits(32):08x}"


def build_scenario(
    network: RouteNetwork,
    seed: int = 1,
    start: float = 1_802_224_800.0,  # 2027-02-10 08:00 Dhaka time
    window_s: float = 3600.0,
    headway_s: tuple[float, float] = (360.0, 600.0),
    riders_per_bus: float = 2.5,
    ping_interval_s: float = 5.0,
    detection_delay_s: tuple[float, float] = (60.0, 150.0),
    fakes: int = 6,
    hint_share: float = 0.0,
    route_ids: set[str] | None = None,
    warm_start: bool = False,
    min_riders_per_bus: int = 0,
    full_trip_riders: int = 0,
) -> Scenario:
    """Buses on every route variant (or only ``route_ids``) and the riders sharing from them.

    ``hint_share`` is the share of riders who tell the app which bus they are
    on; their pings carry ``route_id``.

    With ``warm_start`` the city is already busy at ``start``: buses left
    earlier and are spread along their routes, and pings before ``start`` are
    dropped. Without it, every bus starts at the first stop (as the
    evaluation expects).
    """
    rng = random.Random(seed)
    runs: dict[str, BusRun] = {}
    riders: dict[str, RiderTruth] = {}
    pings: list[Ping] = []

    for vkey, variant in network.variants.items():
        if route_ids is not None and variant.route_id not in route_ids:
            continue
        t = start + rng.uniform(0, headway_s[0])
        if warm_start:
            # Roughly one trip's time earlier (~4 m/s with stops), so buses are everywhere at start.
            t -= variant.length / 4.0 + rng.uniform(0, headway_s[1])
        n = 0
        while t < start + window_s:
            n += 1
            bus_id = f"truth-{vkey.replace(':', '-')}-{n:02d}"
            run = simulate_run(variant, bus_id, t, rng)
            runs[bus_id] = run
            stop_times = [(st, run.arrival_time(st.s)) for st in variant.stops]
            k = max(_poisson(rng, riders_per_bus), min_riders_per_bus)
            for n_rider in range(k + full_trip_riders):
                if len(stop_times) < 2:
                    break
                if len(stop_times) == 2 or n_rider >= k:  # whole trip, or a two-stop route
                    i, j = 0, len(stop_times) - 1
                else:
                    i = rng.randrange(0, len(stop_times) - 2)
                    j = rng.randrange(i + 2, len(stop_times))
                board_t = stop_times[i][1]
                alight_t = stop_times[j][1]
                if board_t is None or alight_t is None:
                    continue
                share_start = board_t + rng.uniform(*detection_delay_s)
                share_end = alight_t
                if share_end - share_start < 60:
                    continue
                dev = _device_id(rng)
                riders[dev] = RiderTruth(dev, bus_id, vkey, share_start, share_end)
                hint = variant.route_id if hint_share > 0 and rng.random() < hint_share else None
                sigma = rng.uniform(5.0, 15.0)
                tp = share_start
                while tp <= share_end:
                    s = run.s_at(tp)
                    if s is not None:
                        lat, lon = _noisy_fix(variant, s, sigma, rng)
                        pings.append(
                            Ping(
                                device_id=dev,
                                ts=tp,
                                lat=lat,
                                lon=lon,
                                accuracy_m=round(sigma * 1.5 + rng.uniform(0, 3), 1),
                                route_id=hint,
                            )
                        )
                    tp += ping_interval_s + rng.uniform(-0.5, 0.5)
            t += rng.uniform(*headway_s)

    if warm_start:
        pings = [p for p in pings if p.ts >= start]
        runs = {k: r for k, r in runs.items() if r.end >= start}
    end = max(r.end for r in runs.values())
    fake_devices = _add_fakes(network, rng, start, end, fakes, pings)
    pings.sort(key=lambda p: p.ts)
    return Scenario(network, runs, riders, fake_devices, pings, start, end, seed)


def _poisson(rng: random.Random, lam: float) -> int:
    limit = math.exp(-lam)
    k, prod = 0, rng.random()
    while prod > limit:
        k += 1
        prod *= rng.random()
    return k


def _add_fakes(network: RouteNetwork, rng: random.Random, start: float, end: float, count: int, pings: list[Ping]) -> set[str]:
    """Three kinds of bad devices: teleporters, mock-location spoofers, off-route walkers."""
    devices: set[str] = set()
    variants = list(network.variants.values())
    for i in range(count):
        dev = _device_id(rng, "fake")
        devices.add(dev)
        kind = i % 3
        t = start + rng.uniform(0, 600)
        t_end = min(end, t + rng.uniform(900, 2400))
        variant = rng.choice(variants)
        s = rng.uniform(0, variant.length)
        wx, wy = network.proj.to_xy(23.7940, 90.4140)  # Gulshan 2, away from the sample routes
        while t < t_end:
            if kind == 0:  # teleporter: random points all over Dhaka
                lat, lon = rng.uniform(23.70, 23.88), rng.uniform(90.34, 90.44)
                pings.append(Ping(dev, t, lat, lon, accuracy_m=10.0))
            elif kind == 1:  # spoofer: fake bus moving fast along a route, mock flag set
                s = (s + 60.0) % variant.length
                lat, lon = variant.latlon_at(s)
                pings.append(Ping(dev, t, lat, lon, accuracy_m=5.0, is_mock=True))
            else:  # walker: someone walking around Gulshan with the app open
                wx += rng.gauss(0, 4)
                wy += rng.gauss(0, 4)
                lat, lon = network.proj.to_latlon(wx, wy)
                pings.append(Ping(dev, t, lat, lon, accuracy_m=12.0))
            t += 5.0
    return devices


# --------------------------------------------------------------------------
# Labelled trips: what testers would record with the app's recorder
# --------------------------------------------------------------------------

LABEL_SPEEDS = {  # (cruise m/s, chance per second of a short stop)
    "walk": (1.3, 0.002),
    "rickshaw": (3.2, 0.01),
    "cng": (7.0, 0.006),
    "car": (9.0, 0.005),
    "motorbike": (10.0, 0.004),
}


def _labelled_lines(label: str, route_id: str | None, fixes: list[tuple], stops: list[tuple]) -> str:
    import json

    lines = [json.dumps({"type": "meta", "version": 1, "label": label, "route_id": route_id,
                         "started": int(fixes[0][0] * 1000)})]
    events = [(t, "fix", lat, lon, acc, spd) for t, lat, lon, acc, spd in fixes]
    events += [(t, "stop", lat, lon, None, None) for t, lat, lon in stops]
    events.sort(key=lambda e: e[0])
    for t, kind, lat, lon, acc, spd in events:
        d = {"type": kind, "ts": int(t * 1000), "lat": round(lat, 6), "lon": round(lon, 6)}
        if kind == "fix":
            d["accuracy_m"] = round(acc, 1)
            if spd is not None:
                d["speed_mps"] = round(max(spd, 0.0), 2)
        lines.append(json.dumps(d, separators=(",", ":")))
    lines.append(json.dumps({"type": "end", "ts": int(fixes[-1][0] * 1000)}))
    return "\n".join(lines) + "\n"


def _fix_at(variant: RouteVariant, s: float, sigma: float, rng: random.Random, offset_m: float = 0.0):
    x, y = variant.point_at(s)
    y += offset_m
    x += rng.gauss(0, sigma)
    y += rng.gauss(0, sigma)
    return variant.proj.to_latlon(x, y)


def build_labelled_trips(network: RouteNetwork, seed: int = 21, bus_trips: int = 12, other_trips: int = 3,
                         start: float = 1_802_224_800.0) -> list[tuple[str, str]]:
    """Synthetic labelled trips: (file name, JSON Lines text) pairs."""
    rng = random.Random(seed)
    variants = list(network.variants.values())
    out: list[tuple[str, str]] = []
    t0 = start

    # Bus trips: board at a stop, tap at every stop, alight at a later stop.
    for k in range(bus_trips):
        variant = variants[k % len(variants)]
        run = simulate_run(variant, f"lab-bus-{k}", t0 + k * 900, rng)
        i = rng.randrange(0, max(1, len(variant.stops) - 3))
        j = rng.randrange(i + 2, len(variant.stops))
        board, alight = run.arrival_time(variant.stops[i].s), run.arrival_time(variant.stops[j].s)
        if board is None or alight is None:
            continue
        sigma = rng.uniform(5, 12)
        fixes, t = [], board
        while t <= alight + 20:
            s = run.s_at(t)
            if s is not None:
                lat, lon = _fix_at(variant, s, sigma, rng)
                s2 = run.s_at(t + 1)
                speed = (s2 - s) if s2 is not None else 0.0
                fixes.append((t, lat, lon, sigma * 1.5, speed + rng.gauss(0, 0.3)))
            t += 5.0
        stops = []
        for st in variant.stops[i + 1 : j + 1]:
            arr = run.arrival_time(st.s)
            if arr is not None:
                lat, lon = _fix_at(variant, st.s, 5, rng)
                stops.append((arr + rng.uniform(0, 6), lat, lon))
        out.append((f"bus-{k:02d}.jsonl", _labelled_lines("bus", variant.route_id, fixes, stops)))

    # Other ways of travelling along the same roads, and a walk away from them.
    n = 0
    for label, (cruise, stop_rate) in LABEL_SPEEDS.items():
        for _ in range(other_trips):
            variant = rng.choice(variants)
            s = rng.uniform(0, variant.length * 0.4)
            t = t0 + rng.uniform(0, 3600)
            off = 600.0 if label == "walk" and n % 2 else 0.0  # some walks are away from routes
            v, pause, fixes = 0.0, 0.0, []
            for sec in range(int(rng.uniform(600, 1200))):
                if pause > 0:
                    pause -= 1
                    v = 0.0
                else:
                    if rng.random() < stop_rate:
                        pause = rng.uniform(5, 40)
                    target = cruise * rng.uniform(0.8, 1.2)
                    v = min(v + 1.0, target) if v < target else max(v - 1.0, target)
                s = min(s + v, variant.length)
                if sec % 5 == 0:
                    lat, lon = _fix_at(variant, s, 8, rng, offset_m=off)
                    fixes.append((t + sec, lat, lon, 12.0, v + rng.gauss(0, 0.3)))
            out.append((f"{label}-{n:02d}.jsonl", _labelled_lines(label, None, fixes, [])))
            n += 1
    return out
