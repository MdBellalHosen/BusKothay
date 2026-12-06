import json

import pytest

from buskothay.geo import DHAKA, haversine_m
from buskothay.models import Ping, parse_timestamp
from buskothay.routes import route_from_geojson


def test_haversine_one_degree_latitude():
    assert haversine_m(23.0, 90.0, 24.0, 90.0) == pytest.approx(111_195, rel=1e-3)


def test_local_projection_round_trip_and_scale():
    x, y = DHAKA.to_xy(23.7578, 90.3897)
    lat, lon = DHAKA.to_latlon(x, y)
    assert (lat, lon) == pytest.approx((23.7578, 90.3897), abs=1e-9)
    # projection distance agrees with great-circle distance at city scale
    x2, y2 = DHAKA.to_xy(23.7290, 90.4210)
    flat = ((x2 - x) ** 2 + (y2 - y) ** 2) ** 0.5
    assert flat == pytest.approx(haversine_m(23.7578, 90.3897, 23.7290, 90.4210), rel=2e-3)


def test_sample_routes_load(network):
    assert set(network.routes) == {"A", "B", "C"}
    assert len(network.variants) == 6
    for route in network.routes.values():
        fwd, rev = route.variants
        assert fwd.length == pytest.approx(rev.length)
        assert [s.stop.id for s in fwd.stops] == [s.stop.id for s in reversed(rev.stops)]
        assert all(a.s < b.s for a, b in zip(fwd.stops, fwd.stops[1:]))


def test_shared_stops_are_one_stop(network):
    serving = {v.route_id for v, _ in network.variants_serving("farmgate")}
    assert serving == {"A", "B", "C"}


def test_projection_of_a_stop(network):
    variant = network.variants["A:0"]
    farmgate = network.stops["farmgate"]
    p = variant.project_latlon(farmgate.lat, farmgate.lon)
    assert p.offset < 1.0
    assert p.s == pytest.approx(variant.stop_s("farmgate"), abs=1.0)
    lat, lon = variant.latlon_at(p.s)
    assert haversine_m(lat, lon, farmgate.lat, farmgate.lon) < 1.0


def test_projection_window(y_network):
    v = y_network.variants["X:0"]
    x, y = 2000.0, 500.0  # on the northbound leg, s = 2500
    assert v.project(x, y).s == pytest.approx(2500)
    # restricting the window to the first kilometre snaps to its end
    p = v.project(x, y, s_min=0, s_max=1000)
    assert p.s == pytest.approx(1000)
    assert p.offset > 1000


def test_point_at_is_clamped(y_network):
    v = y_network.variants["Y:0"]
    assert v.point_at(-50) == pytest.approx((v.xs[0], v.ys[0]))
    assert v.point_at(v.length + 50) == pytest.approx((v.xs[-1], v.ys[-1]))


def test_stop_far_from_line_is_rejected():
    data = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"kind": "route", "id": "Z"},
             "geometry": {"type": "LineString", "coordinates": [[90.39, 23.75], [90.40, 23.75]]}},
            {"type": "Feature", "properties": {"kind": "stop", "id": "far"},
             "geometry": {"type": "Point", "coordinates": [90.395, 23.76]}},
        ],
    }
    route = route_from_geojson(json.loads(json.dumps(data)))
    from buskothay.routes import RouteNetwork

    with pytest.raises(ValueError, match="far"):
        RouteNetwork([route])


def test_parse_timestamp_variants():
    assert parse_timestamp(1_800_000_000) == 1_800_000_000
    assert parse_timestamp(1_800_000_000_000) == 1_800_000_000  # milliseconds
    assert parse_timestamp("2027-02-10T02:00:00Z") == pytest.approx(1_802_224_800)
    with pytest.raises(ValueError):
        parse_timestamp("2027-02-10T02:00:00")  # no timezone
    with pytest.raises(ValueError):
        parse_timestamp(True)


def test_ping_from_dict():
    p = Ping.from_dict({"device_id": "d1", "ts": "2027-02-10T02:00:00Z", "lat": 23.75, "lon": 90.39, "accuracy_m": 9})
    assert p.device_id == "d1" and p.accuracy_m == 9 and not p.is_mock
    for bad in (
        {"ts": 1, "lat": 1, "lon": 1},
        {"device_id": "d", "lat": 1, "lon": 1},
        {"device_id": "d", "ts": 1, "lat": "x", "lon": 1},
        {"device_id": "d", "ts": 1, "lat": float("nan"), "lon": 1},
        [],
    ):
        with pytest.raises(ValueError):
            Ping.from_dict(bad)
