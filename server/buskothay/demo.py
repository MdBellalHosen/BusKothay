"""Demo mode: simulated passengers on the routes, for a public demo link.

Turn it on with ``BUSKOTHAY_DEMO=1``. The server then runs its own simulated
buses, each with one rider sharing from first stop to last, and feeds their
pings into the pipeline in real time, so the map is never empty. Everything
the server shows in demo mode says so: ``/health`` reports ``"demo": true``
and the website shows a "simulated buses" banner. Real pings from phones are
still accepted and mixed in.

The buses are generated on the fly (a few numbers per bus), so this runs in
a small free hosting instance. For offline evaluation with ground truth, use
``simulator/`` instead. Use demo mode on a demo server only: simulated rides
also feed the trip store and the pace model, like real ones.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import math
import random
import time

from .models import Ping
from .routes import RouteNetwork, RouteVariant

log = logging.getLogger("buskothay.demo")


@dataclasses.dataclass
class DemoSettings:
    headway_min: float = 15.0  # minutes between buses of a route, each way
    ping_interval_s: float = 15.0
    hint_share: float = 0.8  # riders who pick their bus in the app
    route_ids: frozenset[str] | None = None  # None: every route
    seed: int = 1


class _Bus:
    """One simulated bus: cruise between stops, wait at each stop."""

    __slots__ = ("variant", "times", "ss", "device", "hint", "next_ping", "sigma")

    def __init__(self, variant: RouteVariant, t0: float, rng: random.Random, hint: bool, interval: float) -> None:
        self.variant = variant
        speed = rng.uniform(4.5, 8.0)  # 16-29 km/h between stops, Dhaka traffic
        stop_s = sorted({st.s for st in variant.stops} | {0.0, variant.length})
        t, self.times, self.ss = t0, [t0], [0.0]
        for a, b in zip(stop_s, stop_s[1:]):
            t += (b - a) / speed
            self.times.append(t)
            self.ss.append(b)
            t += rng.uniform(15.0, 45.0)  # dwell at the stop
            self.times.append(t)
            self.ss.append(b)
        self.device = "demo-" + "".join(rng.choice("0123456789abcdef") for _ in range(10))
        self.hint = variant.route_id if hint else None
        self.next_ping = t0 + rng.uniform(0, interval)
        self.sigma = rng.uniform(5.0, 12.0)

    @property
    def end(self) -> float:
        return self.times[-1]

    def s_at(self, t: float) -> float:
        times, ss = self.times, self.ss
        if t <= times[0]:
            return 0.0
        if t >= times[-1]:
            return ss[-1]
        lo, hi = 0, len(times) - 1
        while hi - lo > 1:
            mid = (lo + hi) // 2
            if times[mid] <= t:
                lo = mid
            else:
                hi = mid
        span = times[hi] - times[lo]
        f = 0.0 if span <= 0 else (t - times[lo]) / span
        return ss[lo] + f * (ss[hi] - ss[lo])


class DemoCity:
    """Buses on every selected route variant, a new one every headway, forever."""

    def __init__(self, network: RouteNetwork, settings: DemoSettings, now: float) -> None:
        self.network = network
        self.settings = settings
        self.rng = random.Random(settings.seed)
        self.buses: list[_Bus] = []
        self.next_departure: dict[str, float] = {}
        h = settings.headway_min * 60
        for key, variant in network.variants.items():
            if settings.route_ids and variant.route_id not in settings.route_ids:
                continue
            if len(variant.stops) < 2 or variant.length < 200:
                continue
            # Warm start: buses that left earlier are already spread along the route.
            trip_s = _Bus(variant, 0.0, self.rng, False, 1.0).end
            t = now - trip_s + self.rng.uniform(0, h)
            while t <= now:
                self._spawn(variant, t, now)
                t += self.rng.uniform(0.75 * h, 1.25 * h)
            self.next_departure[key] = t

    def _spawn(self, variant: RouteVariant, t0: float, now: float) -> None:
        hint = self.rng.random() < self.settings.hint_share
        bus = _Bus(variant, t0, self.rng, hint, self.settings.ping_interval_s)
        # A bus already on the road starts sharing now, not with its whole past.
        bus.next_ping = max(bus.next_ping, now + self.rng.uniform(0, self.settings.ping_interval_s))
        self.buses.append(bus)

    def step(self, now: float) -> list[Ping]:
        """Pings due by ``now``; also starts new buses and retires finished ones."""
        h = self.settings.headway_min * 60
        for key, t in list(self.next_departure.items()):
            if t <= now:
                self._spawn(self.network.variants[key], t, t)
                self.next_departure[key] = t + self.rng.uniform(0.75 * h, 1.25 * h)
        pings: list[Ping] = []
        alive = []
        for bus in self.buses:
            if now > bus.end:
                continue
            alive.append(bus)
            while bus.next_ping <= now:
                ts = bus.next_ping
                bus.next_ping += self.settings.ping_interval_s + self.rng.uniform(-1.0, 1.0)
                lat, lon = bus.variant.latlon_at(bus.s_at(ts))
                dx, dy = self.rng.gauss(0, bus.sigma), self.rng.gauss(0, bus.sigma)
                lat += dy / 111_320.0
                lon += dx / (111_320.0 * math.cos(math.radians(lat)))
                pings.append(
                    Ping(
                        device_id=bus.device,
                        ts=ts,
                        lat=lat,
                        lon=lon,
                        accuracy_m=round(bus.sigma * 1.5, 1),
                        route_id=bus.hint,
                    )
                )
        self.buses = alive
        pings.sort(key=lambda p: p.ts)
        return pings


async def run_demo(get_pipeline, get_network, settings: DemoSettings) -> None:
    """Feed simulated pings into the pipeline forever. ``get_*`` follow route reloads."""
    city: DemoCity | None = None
    while True:
        network = get_network()
        if city is None or city.network is not network:
            city = DemoCity(network, settings, time.time())
            log.info("demo: %d simulated buses on the road", len(city.buses))
        now = time.time()
        pipeline = get_pipeline()
        for ping in city.step(now):
            pipeline.ingest(ping, now=now)
        await asyncio.sleep(1.0)
