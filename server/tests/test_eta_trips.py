import json

import pytest

from buskothay.eta import EtaEstimator, SegmentPaceModel, hour_of_day
from buskothay.trips import JsonlTripStore, TripRecorder, trim_ends

T0 = 1_802_224_800.0  # 08:00 in Dhaka


def test_hour_of_day_uses_dhaka_time():
    assert hour_of_day(T0, 6.0) == 8


def test_baseline_eta():
    est = EtaEstimator(model=None, use_model=False)
    assert est.estimate("A:0", 0, 5.0, 1000, 8) == pytest.approx(200)
    assert est.estimate("A:0", 0, 0.0, 1000, 8) == pytest.approx(500)  # floor speed 2 m/s
    assert est.estimate("A:0", 1000, 5.0, 900, 8) is None  # already passed
    assert est.estimate("A:0", 990, 5.0, 1000, 8) == pytest.approx(2)


def test_pace_model_learns_a_slow_segment():
    m = SegmentPaceModel(bin_m=200)
    for _ in range(5):
        m.observe("A:0", 0, 400, 0, 40, hour=8)  # 10 m/s
        m.observe("A:0", 400, 800, 0, 200, hour=8)  # 2 m/s jam
    tt, cov = m.travel_time("A:0", 0, 800, hour=8)
    assert cov == pytest.approx(1.0)
    assert tt == pytest.approx(240)
    # other hours fall back to the all-day average
    assert m.travel_time("A:0", 0, 800, hour=20)[0] == pytest.approx(240)
    # no data on another route
    assert m.travel_time("B:0", 0, 800, hour=8)[1] == 0


def test_model_beats_live_speed_before_a_jam():
    m = SegmentPaceModel(bin_m=200)
    for _ in range(5):
        m.observe("A:0", 0, 2000, 0, 200, hour=8)
        m.observe("A:0", 2000, 3000, 0, 500, hour=8)
    est = EtaEstimator(model=m)
    base = EtaEstimator(model=None, use_model=False)
    truth = 100 + 500  # 1 km free flow, then the 1 km jam
    model_err = abs(est.estimate("A:0", 1000, 10.0, 3000, 8) - truth)
    base_err = abs(base.estimate("A:0", 1000, 10.0, 3000, 8) - truth)
    assert model_err < base_err


def test_pace_model_round_trip(tmp_path):
    m = SegmentPaceModel()
    m.observe("A:0", 0, 1000, 0, 120, hour=9)
    path = tmp_path / "pace.json"
    m.save(path)
    m2 = SegmentPaceModel.load(path)
    assert m2.travel_time("A:0", 0, 1000, 9) == m.travel_time("A:0", 0, 1000, 9)
    assert SegmentPaceModel.load_or_new(tmp_path / "missing.json").stats == {}


def _straight_points(n, step_m=50.0):
    # ~50 m per point heading east at Dhaka's latitude
    return [(T0 + 5 * i, 23.75, 90.39 + i * step_m / 101_900, i * step_m) for i in range(n)]


def test_trim_ends_removes_both_ends():
    pts = _straight_points(41)  # 2 km
    kept = trim_ends(pts, 200)
    # the first kept point is the first one at least 200 m in (points are 50 m apart)
    assert 200 <= kept[0][3] <= 250
    assert 1750 <= kept[-1][3] <= 1800
    assert trim_ends(_straight_points(8), 200) == []  # 350 m trip: nothing left


def test_recorder_stores_anonymous_trimmed_trips(tmp_path):
    store = JsonlTripStore(tmp_path)
    rec = TripRecorder(store, trim_m=200)
    for t, lat, lon, s in _straight_points(41):
        rec.add("secret-device-id", "A:0", t, lat, lon, s)
    record = rec.finish("secret-device-id")
    assert record is not None and record["route_id"] == "A" and record["direction"] == 0
    text = "".join(f.read_text() for f in tmp_path.glob("*.jsonl"))
    assert "secret-device-id" not in text
    stored = store.read_all()
    assert len(stored) == 1
    assert json.dumps(stored[0]["points"]) == json.dumps(record["points"])


def test_store_cleanup(tmp_path):
    store = JsonlTripStore(tmp_path)
    (tmp_path / "2020-01-01.jsonl").write_text("{}\n")
    (tmp_path / "2027-02-10.jsonl").write_text("{}\n")
    removed = store.cleanup(retention_days=30, now=T0)
    assert removed == 1
    assert [f.name for f in tmp_path.glob("*.jsonl")] == ["2027-02-10.jsonl"]
