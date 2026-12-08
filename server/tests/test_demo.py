"""Demo mode feeds simulated riders into the pipeline in real time."""

import asyncio
from pathlib import Path

from buskothay.config import Params, Settings
from buskothay.demo import DemoSettings, run_demo
from buskothay.pipeline import Pipeline
from buskothay.routes import RouteNetwork

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "sample-routes"


def test_demo_feeds_pings_and_buses_appear():
    net = RouteNetwork.from_geojson_dir(SAMPLE)
    pipe = Pipeline(net, Params(), learn=False)

    async def go():
        task = asyncio.create_task(run_demo(lambda: pipe, lambda: net, DemoSettings(headway_min=5, window_s=900)))
        await asyncio.sleep(3.5)
        task.cancel()

    asyncio.run(go())
    assert pipe.counters["received"] > 0
    assert pipe.counters["accepted"] > 0


def test_demo_setting_from_env(monkeypatch):
    monkeypatch.setenv("BUSKOTHAY_DEMO", "1")
    monkeypatch.setenv("DEMO_ROUTES", "ramjan, bikash")
    s = Settings.from_env()
    assert s.demo and s.demo_routes == ("ramjan", "bikash")
    monkeypatch.setenv("BUSKOTHAY_DEMO", "0")
    assert not Settings.from_env().demo
