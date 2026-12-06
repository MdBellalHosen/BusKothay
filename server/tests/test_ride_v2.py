import json
from pathlib import Path

import pytest

from buskothay.labelled import parse_trip
from buskothay.ride_features import DEFAULT_MODEL, FEATURE_NAMES, RideClassifier, WindowFix, compute_features
from simulator.labelled_eval import detect_ride
from simulator.synth import build_labelled_trips

VECTORS = Path(__file__).resolve().parents[2] / "ml" / "test_vectors.json"


def straight(n, speed, start_lat=23.75, stop_every=None, stop_len=0):
    """Fixes every 5 s heading north at `speed`, optionally stopping for stop_len fixes."""
    out, lat, t = [], start_lat, 0.0
    for i in range(n):
        v = speed
        if stop_every and i % stop_every < stop_len:
            v = 0.0
        lat += v * 5 / 111_195
        out.append(WindowFix(t, lat, 90.39, v))
        t += 5
    return out


def test_features_of_steady_driving():
    f = dict(zip(FEATURE_NAMES, compute_features(straight(40, 8.0), bus_stops=[])))
    assert f["mean_speed"] == pytest.approx(8.0)
    assert f["std_speed"] == pytest.approx(0.0)
    assert f["stopped_share"] == 0
    assert f["stops_per_km"] == 0
    assert f["bus_stop_share"] == 0.5  # no stops: no evidence


def test_stops_at_bus_stops_are_counted():
    fixes = straight(60, 7.0, stop_every=20, stop_len=6)  # three 25 s stops
    stop_positions = []
    run = []
    for f in fixes + [WindowFix(1e9, 0, 0, 9.0)]:
        if f.speed == 0:
            run.append(f)
        elif run:
            stop_positions.append((sum(x.lat for x in run) / len(run), 90.39))
            run = []
    f_at = dict(zip(FEATURE_NAMES, compute_features(fixes, bus_stops=stop_positions)))
    f_away = dict(zip(FEATURE_NAMES, compute_features(fixes, bus_stops=[(23.0, 90.0)])))
    assert f_at["stops_per_km"] > 0
    assert f_at["bus_stop_share"] == 1.0
    assert f_away["bus_stop_share"] == 0.0
    assert f_at["mean_stop_s"] == pytest.approx(25.0)


def test_model_file_and_test_vectors_agree():
    model = RideClassifier.load(DEFAULT_MODEL)
    data = json.loads(VECTORS.read_text())
    stops = [tuple(s) for s in data["bus_stops"]]
    assert data["cases"]
    for case in data["cases"]:
        fixes = [WindowFix(ts, lat, lon, sp) for ts, lat, lon, sp in case["fixes"]]
        feats = compute_features(fixes, stops)
        assert feats == pytest.approx(case["features"], rel=1e-9, abs=1e-9)
        assert model.probability(feats) == pytest.approx(case["probability"], abs=1e-9)


def test_v2_keeps_buses_and_drops_most_other_vehicles(network):
    model = RideClassifier.load(DEFAULT_MODEL)
    trips = [parse_trip(t, name=n) for n, t in build_labelled_trips(network, seed=301, bus_trips=8, other_trips=3)]
    bus = [t for t in trips if t.label == "bus"]
    others = [t for t in trips if t.label in ("car", "cng", "motorbike", "rickshaw")]
    v2_bus = sum(detect_ride(t, network, model)[0] for t in bus)
    v1_other = sum(detect_ride(t, network)[0] for t in others)
    v2_other = sum(detect_ride(t, network, model)[0] for t in others)
    assert v2_bus >= len(bus) - 1
    assert v2_other < v1_other
    assert v2_other <= len(others) // 2
