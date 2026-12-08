import pytest

from buskothay.config import FusionParams
from buskothay.fusion import Fusion, weighted_median

T0 = 1_802_224_800.0
V = "Y:0"


def step(f, positions, t, confirmed=True, weights=None):
    for i, (dev, s) in enumerate(positions.items()):
        w = 1.0 if weights is None else weights[i]
        f.update_rider(dev, {V: (s, confirmed)}, t, w)
    f.tick(t)
    return f.views(t)[V]


def test_weighted_median():
    assert weighted_median([1, 2, 100], [1, 1, 1]) == 2
    assert weighted_median([1, 2, 100], [0.1, 0.1, 5]) == 100


def test_two_riders_on_one_bus_make_one_bus(y_network):
    f = Fusion(y_network)
    for k in range(10):
        views = step(f, {"a": 100 + 8 * 5 * k, "b": 120 + 8 * 5 * k}, T0 + 5 * k)
    assert len(views) == 1
    assert views[0].riders == 2
    assert views[0].s == pytest.approx(100 + 8 * 45 + 10, abs=15)
    assert views[0].speed_mps == pytest.approx(8, abs=1)


def test_riders_far_apart_are_two_buses(y_network):
    f = Fusion(y_network)
    for k in range(5):
        views = step(f, {"a": 100 + 40 * k, "b": 2100 + 40 * k}, T0 + 5 * k)
    assert len(views) == 2


def test_bad_phone_cannot_drag_the_bus(y_network):
    f = Fusion(y_network)
    for k in range(6):
        t = T0 + 5 * k
        s = 500 + 40 * k
        views = step(f, {"a": s, "b": s + 5, "c": s + 90}, t, weights=[1.0, 1.0, 0.3])
    bus = max(views, key=lambda v: v.riders)
    assert abs(bus.s - (500 + 40 * 5)) < 20


def test_buses_close_for_a_minute_are_merged(y_network):
    p = FusionParams(join_distance_m=10)  # force two buses at first
    f = Fusion(y_network, p)
    for k in range(20):
        views = step(f, {"a": 1000 + 30 * k, "b": 1030 + 30 * k}, T0 + 5 * k)
    assert len(views) == 1
    assert views[0].riders == 2


def test_bus_fades_then_disappears(y_network):
    f = Fusion(y_network)
    step(f, {"a": 100}, T0)
    step(f, {"a": 140}, T0 + 5)
    f.remove_rider("a")
    f.tick(T0 + 30)
    views = f.views(T0 + 30)[V]
    assert len(views) == 1 and views[0].riders == 0 and views[0].age_s == pytest.approx(25)
    f.tick(T0 + 200)
    assert f.views(T0 + 200)[V] == []


def test_unconfirmed_guess_disappears_at_once(y_network):
    f = Fusion(y_network)
    f.update_rider("a", {"X:0": (100, False), "Y:0": (100, False)}, T0, 1.0)
    assert f.bus_count() == 2
    f.update_rider("a", {"Y:0": (140, True)}, T0 + 5, 1.0)  # route resolved
    assert f.bus_count() == 1
    assert f.views(T0 + 5)["X:0"] == []


def test_new_bus_average_speed_is_learned_quickly(y_network):
    # Before: the average started at 0 and crept up 5% per ping, so a new
    # bus at 8 m/s still looked like a 2 m/s bus minutes later.
    f = Fusion(y_network)
    views = step(f, {"a": 100}, T0)
    assert views[0].avg_speed_mps > 3  # a typical speed, not 0
    for k in range(1, 5):
        views = step(f, {"a": 100 + 8 * 15 * k}, T0 + 15 * k)
    assert 5 < views[0].avg_speed_mps < 8  # already moving towards 8
    for k in range(5, 21):
        views = step(f, {"a": 100 + 8 * 15 * k}, T0 + 15 * k)
    assert views[0].avg_speed_mps == pytest.approx(8, abs=1)
