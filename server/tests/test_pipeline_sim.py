"""End-to-end: synthetic buses and riders through the whole pipeline."""

import statistics

import pytest

from buskothay.pipeline import Pipeline
from simulator.evaluate import evaluate, run
from simulator.synth import build_scenario


@pytest.fixture(scope="module")
def report(network):
    return evaluate(network, seed_train=11, seed_test=12, window_s=1200)


def test_route_matching_quality(report):
    assert report.confirmed_correct / report.confirmed_pings >= 0.98
    assert report.wrong_first_confirm <= 1
    assert report.ambiguous_has_truth / report.ambiguous_pings >= 0.95


def test_buses_are_shown_where_they_are(report):
    assert report.covered_any_ticks / report.active_bus_ticks >= 0.9
    assert statistics.median(report.pos_errors) < 50


def test_learned_arrivals_beat_the_baseline(report):
    assert statistics.median(report.eta_err_model) < statistics.median(report.eta_err_base)


def test_fake_devices_never_reach_the_map(report):
    assert report.fake_devices > 0
    assert not report.fakes_on_map


def test_snapshots_and_stop_etas(network):
    scenario = build_scenario(network, seed=5, window_s=900)
    pipe = Pipeline(network)
    mid = scenario.start + 1200
    early = [p for p in scenario.pings if p.ts <= mid]
    scenario.pings = early
    scenario.end = mid
    run(pipe, scenario)
    snap = pipe.route_snapshot("A", now=mid)
    assert snap["type"] == "buses" and snap["route_id"] == "A"
    for bus in snap["buses"]:
        assert {"id", "lat", "lon", "direction", "confirmed", "age_s"} <= set(bus)
    etas = pipe.stop_etas("farmgate", now=mid)
    assert etas == sorted(etas, key=lambda e: e["eta_s"])
    assert all(e["route_id"] in {"A", "B", "C"} for e in etas)
    stats = pipe.stats()
    assert stats["counters"]["received"] == len(early)
