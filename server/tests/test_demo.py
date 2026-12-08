"""Demo mode feeds simulated riders into the pipeline in real time."""

import asyncio
from pathlib import Path

from buskothay.config import Params, Settings
from buskothay.demo import DemoCity, DemoSettings, run_demo
from buskothay.pipeline import Pipeline
from buskothay.routes import RouteNetwork

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample-routes"


def test_demo_feeds_pings_and_buses_appear():
    net = RouteNetwork.from_geojson_dir(SAMPLE)
    pipe = Pipeline(net, Params(), learn=False)

    async def go():
        task = asyncio.create_task(run_demo(lambda: pipe, lambda: net, DemoSettings(headway_min=5, ping_interval_s=1)))
        await asyncio.sleep(3.5)
        task.cancel()

    asyncio.run(go())
    assert pipe.counters["received"] > 0
    assert pipe.counters["accepted"] > 0


def test_demo_city_spreads_buses_and_keeps_them_coming():
    net = RouteNetwork.from_geojson_dir(SAMPLE)
    city = DemoCity(net, DemoSettings(headway_min=5, ping_interval_s=10), now=1_000_000.0)
    first = len(city.buses)
    assert first >= len(net.variants)  # buses on every direction from the start
    seen = set()
    t = 1_000_000.0
    for _ in range(3 * 3600 // 30):  # three hours, in 30 s steps
        t += 30
        pings = city.step(t)
        assert all(t - 40 <= p.ts <= t for p in pings)
        seen |= {p.device_id for p in pings}
        assert len(city.buses) <= first * 3  # finished buses are retired
    assert len(seen) > first  # new buses kept leaving


def test_demo_setting_from_env(monkeypatch):
    monkeypatch.setenv("BUSKOTHAY_DEMO", "1")
    monkeypatch.setenv("DEMO_ROUTES", "ramjan, bikash")
    s = Settings.from_env()
    assert s.demo and s.demo_routes == ("ramjan", "bikash")
    monkeypatch.setenv("BUSKOTHAY_DEMO", "0")
    assert not Settings.from_env().demo
