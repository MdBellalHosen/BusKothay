import random

from buskothay.config import MatchingParams
from buskothay.matching import RouteMatcher, isotonic_rss, median3

T0 = 1_802_224_800.0


def drive(matcher, network, path_xy, dev="d1", t0=T0, dt=5.0, noise=0.0, seed=0):
    rng = random.Random(seed)
    results = []
    for i, (x, y) in enumerate(path_xy):
        lat, lon = network.proj.to_latlon(x + rng.gauss(0, noise), y + rng.gauss(0, noise))
        results.append(matcher.update(dev, t0 + dt * i, lat, lon, 10.0))
    return results


def line(x0, y0, x1, y1, step):
    n = int(max(abs(x1 - x0), abs(y1 - y0)) // step)
    return [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n + 1)]


def test_isotonic_rss():
    assert isotonic_rss([1, 2, 3]) == 0
    assert isotonic_rss([3, 2, 1]) > 0
    assert isotonic_rss([1, 3, 2, 4]) == 0.5  # 3 and 2 pool to 2.5
    assert median3([0, 0, 100, 0, 0]) == [0, 0, 0, 0, 0]


def test_shared_road_stays_ambiguous_then_confirms_after_split(y_network):
    m = RouteMatcher(y_network)
    path = line(200, 0, 2000, 0, 60) + line(2000, 60, 2000, 1500, 60)  # turn north: route X
    res = drive(m, y_network, path, noise=8)
    on_shared = res[: len(line(200, 0, 2000, 0, 60)) - 2]
    assert not any(r.confirmed for r in on_shared)
    assert {k for k, _ in on_shared[-1].candidates} == {"X:0", "Y:0"}
    assert res[-1].confirmed and res[-1].best == "X:0"


def test_direction_is_learned_from_motion(y_network):
    m = RouteMatcher(y_network)
    res = drive(m, y_network, line(3800, 0, 2600, 0, 60), noise=8)  # westbound on Y only
    assert res[-1].confirmed
    assert res[-1].best == "Y:1"


def test_stationary_phone_never_confirms(y_network):
    m = RouteMatcher(y_network)
    res = drive(m, y_network, [(3000, 0)] * 60, noise=12, seed=3)
    assert not any(r.confirmed for r in res)


def test_off_network_phone(y_network):
    m = RouteMatcher(y_network)
    res = drive(m, y_network, line(500, 800, 900, 800, 40))  # 800 m away from both routes
    assert all(not r.on_network for r in res)


def test_single_outlier_does_not_confirm_the_other_branch(y_network):
    m = RouteMatcher(y_network)
    shared = line(500, 0, 1990, 0, 60)
    res = drive(m, y_network, shared, noise=5)
    assert not res[-1].confirmed
    # one wild fix on X's northbound leg, then the bus dwells at the junction
    t = T0 + 5 * len(shared)
    lat, lon = y_network.proj.to_latlon(2000, 120)
    r = m.update("d1", t, lat, lon, 10.0)
    assert not r.confirmed
    for k in range(1, 12):
        lat, lon = y_network.proj.to_latlon(1995, 0)
        r = m.update("d1", t + 5 * k, lat, lon, 10.0)
        assert not r.confirmed


def test_new_trip_after_long_gap(y_network):
    m = RouteMatcher(y_network, MatchingParams(trip_gap_s=60))
    drive(m, y_network, line(2500, 0, 3500, 0, 60))
    lat, lon = y_network.proj.to_latlon(3600, 0)
    r = m.update("d1", T0 + 10_000, lat, lon, 10.0)
    assert r.new_trip
    assert not r.confirmed
