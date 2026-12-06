from buskothay.geo import DHAKA
from buskothay.models import Ping
from buskothay.validation import Validator

T0 = 1_802_224_800.0


def ping(t, x=0.0, y=0.0, dev="d1", **kw):
    lat, lon = DHAKA.to_latlon(x, y)
    return Ping(device_id=dev, ts=t, lat=lat, lon=lon, **kw)


def test_accepts_normal_track():
    v = Validator()
    for i in range(10):
        assert v.check(ping(T0 + 5 * i, x=40.0 * i), now=T0 + 5 * i).ok


def test_rejects_bad_pings():
    v = Validator()
    assert v.check(ping(T0, is_mock=True), T0).reason == "mock_location"
    assert v.check(Ping("d", T0, 40.0, -74.0), T0).reason == "outside_area"
    assert v.check(ping(T0, accuracy_m=150.0), T0).reason == "low_accuracy"
    assert v.check(ping(T0, speed_mps=50.0), T0).reason == "too_fast"
    assert v.check(ping(T0 + 120), T0).reason == "future_timestamp"
    assert v.check(ping(T0 - 600), T0).reason == "stale_timestamp"


def test_rate_limit_and_order():
    v = Validator()
    assert v.check(ping(T0), T0).ok
    assert v.check(ping(T0 + 0.5, x=1), T0 + 0.5).reason == "rate_limited"
    assert v.check(ping(T0 - 1, x=1), T0).reason == "out_of_order"


def test_single_jump_dropped_then_track_continues():
    v = Validator()
    assert v.check(ping(T0, x=0), T0).ok
    assert v.check(ping(T0 + 5, x=600), T0 + 5).reason == "jump"  # 120 m/s
    assert v.check(ping(T0 + 10, x=60), T0 + 10).ok  # back on track


def test_consistent_jumps_mean_real_relocation():
    v = Validator()
    assert v.check(ping(T0, x=0), T0).ok
    # after a long tunnel the phone is 3 km away and stays there
    results = [v.check(ping(T0 + 5 * k, x=3000 + 20 * k), T0 + 5 * k).ok for k in range(1, 5)]
    assert results[:2] == [False, False]
    assert results[2] is True
    assert results[3] is True
