import json
import re

import pytest

from buskothay.labelled import LabelledTripStore, parse_trip
from buskothay.ride_rules import RideDetector, RideState
from simulator.labelled_eval import detect_ride, evaluate
from simulator.synth import build_labelled_trips

T0_MS = 1_802_224_800_000


def trip_text(label="bus", n=5, stops=1):
    lines = [json.dumps({"type": "meta", "version": 1, "label": label, "route_id": "A", "started": T0_MS})]
    for i in range(n):
        lines.append(json.dumps({"type": "fix", "ts": T0_MS + 5000 * i, "lat": 23.80 - i * 1e-4, "lon": 90.37,
                                 "accuracy_m": 8, "speed_mps": 6.0}))
    for k in range(stops):
        lines.append(json.dumps({"type": "stop", "ts": T0_MS + 7000 * (k + 1), "lat": 23.80, "lon": 90.37}))
    lines.append(json.dumps({"type": "end", "ts": T0_MS + 5000 * n}))
    return "\n".join(lines)


def test_parse_valid_trip():
    trip = parse_trip(trip_text())
    assert trip.label == "bus" and trip.route_id == "A"
    assert len(trip.fixes) == 5 and len(trip.stops) == 1
    assert trip.fixes[0].ts == pytest.approx(T0_MS / 1000)
    assert trip.summary()["duration_s"] == 20


@pytest.mark.parametrize(
    "text, message",
    [
        ("", "empty"),
        ('{"type":"fix"}', "meta"),
        ('{"type":"meta","label":"plane","started":1}', "label"),
        ('{"type":"meta","label":"bus","started":1}\n{"type":"fix","ts":1,"lat":"x","lon":1}', "lat"),
        ('{"type":"meta","label":"bus","started":1}\n{"type":"fix","ts":1,"lat":1,"lon":1}', "at least 2"),
        ('{"type":"meta","label":"bus","started":1}\nnot json', "not JSON"),
        ('{"type":"meta","label":"bus","started":1}\n{"type":"teleport"}', "unknown type"),
    ],
)
def test_parse_rejects_bad_files(text, message):
    with pytest.raises(ValueError, match=message):
        parse_trip(text)


def test_store_save_list_and_safe_paths(tmp_path):
    store = LabelledTripStore(tmp_path)
    trip = store.save(trip_text(label="rickshaw"))
    assert re.fullmatch(r"\d{8}-rickshaw-[0-9a-f]{8}", trip.name)
    listed = store.list()
    assert [t["id"] for t in listed] == [trip.name]
    assert store.path(trip.name) is not None
    assert store.path("../secret") is None
    assert store.path("nope-nope-nope") is None


def test_python_ride_rules_match_the_app():
    road = [(23.75, 90.37), (23.75, 90.415)]
    det = RideDetector([road])
    deg_per_m = 1 / (111_195 * 0.9153)
    x, riding_at = 100.0, None
    for t in range(0, 301, 5):
        moving = (t % 60) < 40
        if moving:
            x += 35
        st = det.on_fix(float(t), 23.75, 90.37 + x * deg_per_m, 10.0, 7.0 if moving else 0.0)
        if st == RideState.RIDING and riding_at is None:
            riding_at = t
    assert riding_at is not None and 120 <= riding_at <= 180
    walker = RideDetector([road])
    assert all(
        walker.on_fix(float(t), 23.75, 90.37 + 6.5 * t / 5 * deg_per_m, 10.0, 1.3) == RideState.IDLE
        for t in range(0, 601, 5)
    )


def test_synthetic_labelled_evaluation(network):
    trips = [parse_trip(text, name=name) for name, text in build_labelled_trips(network, bus_trips=6, other_trips=1)]
    bus = [t for t in trips if t.label == "bus"]
    assert sum(detect_ride(t, network)[0] for t in bus) >= 5
    walks = [t for t in trips if t.label == "walk"]
    assert not any(detect_ride(t, network)[0] for t in walks)
    report = evaluate(trips, network)
    assert "## Ride detection" in report and "## Route matching" in report and "## Arrival estimates" in report
