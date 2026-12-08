"""Demo mode: simulated passengers on every route, for a public demo link.

Turn it on with ``BUSKOTHAY_DEMO=1``. The server then makes its own
simulated buses (with ``simulator.synth``) and feeds their riders' pings into
the pipeline in real time, so the map is never empty. Everything the server
shows in demo mode says so: ``/health`` reports ``"demo": true`` and the
website shows a "simulated buses" banner. Real pings from phones are still
accepted and mixed in.

The scenario is rebuilt with a new seed when it runs out. Use demo mode on a
demo server only: simulated rides also feed the trip store and the pace
model, like real ones.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import sys
import time
from pathlib import Path

log = logging.getLogger("buskothay.demo")

REPO_ROOT = Path(__file__).resolve().parents[2]


@dataclasses.dataclass
class DemoSettings:
    headway_min: float = 15.0  # minutes between buses of a route, each way
    window_s: float = 3600.0  # bus departures per scenario
    ping_interval_s: float = 15.0
    hint_share: float = 0.8  # riders who pick their bus in the app
    route_ids: frozenset[str] | None = None  # None: every route


def _build(network, settings: DemoSettings, seed: int):
    if str(REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(REPO_ROOT))
    from simulator.synth import build_scenario

    h = settings.headway_min * 60
    return build_scenario(
        network,
        seed=seed,
        window_s=settings.window_s,
        headway_s=(h * 0.75, h * 1.25),
        riders_per_bus=0.5,
        ping_interval_s=settings.ping_interval_s,
        fakes=3,
        hint_share=settings.hint_share,
        route_ids=set(settings.route_ids) if settings.route_ids else None,
        warm_start=True,
        full_trip_riders=1,
    )


async def run_demo(get_pipeline, get_network, settings: DemoSettings) -> None:
    """Feed simulated pings into the pipeline forever. ``get_*`` follow route reloads."""
    seed = 1
    while True:
        network = get_network()
        started = time.perf_counter()
        scenario = await asyncio.to_thread(_build, network, settings, seed)
        log.info(
            "demo: %d buses, %d riders, %d pings (built in %.0f s)",
            len(scenario.runs),
            len(scenario.riders),
            len(scenario.pings),
            time.perf_counter() - started,
        )
        offset = time.time() - scenario.start
        pings = scenario.pings
        i = 0
        while i < len(pings):
            if get_network() is not network:
                break  # routes were edited in the admin web: rebuild on the new routes
            now = time.time()
            pipeline = get_pipeline()
            while i < len(pings) and pings[i].ts + offset <= now:
                p = pings[i]
                pipeline.ingest(dataclasses.replace(p, ts=p.ts + offset), now=now)
                i += 1
            await asyncio.sleep(1.0)
        seed += 1
