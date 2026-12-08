"""Many bus companies: names, search, route hints, arrival at your place, and scale."""

import math
import random
import time

from buskothay.config import Params
from buskothay.geo import DHAKA
from buskothay.matching import RouteMatcher
from buskothay.models import Ping
from buskothay.pipeline import Pipeline
from buskothay.routes import Operator, Route, RouteNetwork, Stop, route_from_geojson
from buskothay.search import match_score, sound_key

T0 = 1_802_224_800.0


def xy_route(route_id: str, points_xy: list[tuple[float, float]], stop_every: int = 1) -> Route:
    coords = [DHAKA.to_latlon(x, y) for x, y in points_xy]
    stops = [
        Stop(id=f"{route_id.lower()}{i}", name=f"{route_id}{i}", name_bn="", lat=lat, lon=lon)
        for i, (lat, lon) in enumerate(coords)
        if i % stop_every == 0 or i == len(coords) - 1
    ]
    return Route(id=route_id, name=route_id, name_bn="", color="#000", coords_latlon=coords, stops=stops)


def line(x0, y0, x1, y1, step):
    n = int(max(abs(x1 - x0), abs(y1 - y0)) // step)
    return [(x0 + (x1 - x0) * k / n, y0 + (y1 - y0) * k / n) for k in range(n + 1)]


def drive(matcher, path_xy, hint=None, noise=8.0, seed=0, dev="d1"):
    rng = random.Random(seed)
    out = []
    for i, (x, y) in enumerate(path_xy):
        lat, lon = DHAKA.to_latlon(x + rng.gauss(0, noise), y + rng.gauss(0, noise))
        out.append(matcher.update(dev, T0 + 5 * i, lat, lon, 10.0, route_hint=hint))
    return out


def corridor(n_routes: int) -> RouteNetwork:
    """n companies on exactly the same 3 km road, like Mirpur Road at rush hour."""
    routes = []
    for i in range(n_routes):
        r = xy_route(f"C{i}", [(0, 0), (1000, 0), (2000, 0), (3000, 0)])
        r.operators = [Operator(f"Company {i} Paribahan")]
        routes.append(r)
    return RouteNetwork(routes, proj=DHAKA)


# ---------------------------------------------------------------------- names
def test_sound_key_folds_common_spellings():
    assert sound_key("Ramjan") == sound_key("Romjan") == sound_key("Ramzan")
    assert sound_key("Motijheel") == sound_key("Motijeel")


def test_match_score():
    assert match_score("romjan", "Ramjan Paribahan") > 0.5
    assert match_score("rampura", "Rampura Bridge") > match_score("romjan", "Ramjan Paribahan")
    assert match_score("রমজান", "রমজান পরিবহন") > 0.5
    assert match_score("ramjan", "Rajdhani Super") == 0.0
    assert match_score("", "anything") == 0.0
    assert match_score("ramjan xyzzy", "Ramjan Paribahan") == 0.0  # every word must match


def test_route_file_operators_and_search():
    data = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {
                    "kind": "route",
                    "id": "ramjan",
                    "name": "Uttara - Rampura",
                    "operators": [{"name": "Ramjan Paribahan", "name_bn": "রমজান পরিবহন"}, "Second Co"],
                    "aliases": ["Romjan"],
                },
                "geometry": {"type": "LineString", "coordinates": [[90.40, 23.80], [90.42, 23.76]]},
            },
            {
                "type": "Feature",
                "properties": {"kind": "stop", "id": "uttara", "name": "Uttara"},
                "geometry": {"type": "Point", "coordinates": [90.40, 23.80]},
            },
            {
                "type": "Feature",
                "properties": {"kind": "stop", "id": "rampura", "name": "Rampura"},
                "geometry": {"type": "Point", "coordinates": [90.42, 23.76]},
            },
        ],
    }
    route = route_from_geojson(data)
    assert [o.name for o in route.operators] == ["Ramjan Paribahan", "Second Co"]
    assert route.title == "Ramjan Paribahan"
    other = route_from_geojson(
        {
            **data,
            "features": [
                {**data["features"][0], "properties": {"kind": "route", "id": "other", "name": "Other"}},
                *data["features"][1:],
            ],
        }
    )
    net = RouteNetwork([route, other])
    assert [r.id for r, _ in net.search("romjan")] == ["ramjan"]
    assert [r.id for r, _ in net.search("রমজান")] == ["ramjan"]
    found = dict((r.id, why) for r, why in net.search("rampura"))
    assert found == {"ramjan": "name", "other": "stop"}  # both go to Rampura
    assert route.to_summary()["operators"][0]["name_bn"] == "রমজান পরিবহন"


# --------------------------------------------------------------- spatial index
def test_routes_near_matches_brute_force():
    rng = random.Random(4)
    routes = []
    for i in range(40):
        x0, y0 = rng.uniform(-8000, 8000), rng.uniform(-8000, 8000)
        pts = [(x0, y0)]
        for _ in range(4):
            pts.append((pts[-1][0] + rng.uniform(-2500, 2500), pts[-1][1] + rng.uniform(-2500, 2500)))
        routes.append(xy_route(f"R{i}", pts, stop_every=10))
    net = RouteNetwork(routes, proj=DHAKA)
    for _ in range(200):
        x, y = rng.uniform(-9000, 9000), rng.uniform(-9000, 9000)
        lat, lon = DHAKA.to_latlon(x, y)
        for radius in (100, 400, 1500):
            got = {r.id for r, _ in net.routes_near(lat, lon, radius)}
            want = {r.id for r in routes if r.variants[0].project(*DHAKA.to_xy(lat, lon)).offset <= radius}
            assert got == want


# ------------------------------------------------------------------ route hint
def test_shared_road_without_hint_stays_unresolved():
    net = corridor(5)
    res = drive(RouteMatcher(net), line(100, 0, 2900, 0, 60))
    assert not any(r.confirmed for r in res)


def test_hint_picks_the_company_on_a_shared_road():
    net = corridor(30)
    res = drive(RouteMatcher(net), line(100, 0, 2900, 0, 60), hint="C17", seed=1)
    assert res[-1].confirmed and res[-1].best == "C17:0"


def test_wrong_hint_is_overruled_by_gps(y_network):
    # The rider says X, but rides on where only Y goes (east past the split).
    path = line(200, 0, 2000, 0, 60) + line(2060, 0, 3800, 0, 60)
    res = drive(RouteMatcher(y_network), path, hint="X", seed=2)
    assert res[-1].confirmed and res[-1].best == "Y:0"


def test_unknown_hint_is_ignored(y_network):
    m = RouteMatcher(y_network)
    lat, lon = DHAKA.to_latlon(500, 0)
    assert m.update("d1", T0, lat, lon, 10.0, route_hint="nope").on_network


def test_ping_route_id_field():
    base = {"device_id": "d", "ts": T0, "lat": 23.8, "lon": 90.4}
    assert Ping.from_dict(base).route_id is None
    assert Ping.from_dict({**base, "route_id": "ramjan"}).route_id == "ramjan"
    for bad in (5, "", "x" * 41):
        try:
            Ping.from_dict({**base, "route_id": bad})
        except ValueError:
            continue
        if bad == "":
            continue  # empty means "not picked"
        raise AssertionError(f"accepted route_id={bad!r}")


# ------------------------------------------------------------ arrival at a place
def test_eta_to_a_place_on_the_road():
    net = corridor(3)
    pipe = Pipeline(net, Params(), learn=False)
    path = line(100, 0, 1200, 0, 50)
    rng = random.Random(3)
    t = T0
    for i, (x, y) in enumerate(path):
        t = T0 + 5 * i
        lat, lon = DHAKA.to_latlon(x + rng.gauss(0, 5), y + rng.gauss(0, 5))
        pipe.ingest(Ping("rider", t, lat, lon, 8.0, route_id="C1"), now=t)
    me_lat, me_lon = DHAKA.to_latlon(2500, 60)  # 60 m off the road, ahead of the bus
    [item] = pipe.etas_to_point(me_lat, me_lon, [("C1", 60.0)], now=t)
    assert item["walk_m"] == 60 and item["live_buses"] == 1
    d0 = next(d for d in item["directions"] if d["direction"] == 0)
    d1 = next(d for d in item["directions"] if d["direction"] == 1)
    assert len(d0["buses"]) == 1 and d1["buses"] == []
    bus = d0["buses"][0]
    assert 1150 <= bus["distance_m"] <= 1500
    assert 60 <= bus["eta_s"] <= 600  # ~1.3 km at ~10 m/s, with the speed floor
    assert item["next_eta_s"] == bus["eta_s"]
    # Behind the bus: it already passed, so nothing is coming that way.
    back_lat, back_lon = DHAKA.to_latlon(300, 0)
    [behind] = pipe.etas_to_point(back_lat, back_lon, [("C1", 0.0)], now=t)
    assert behind["next_eta_s"] is None


# ----------------------------------------------------------------------- scale
def test_three_hundred_routes_stay_fast():
    """Dhaka has a few hundred bus routes; matching must not slow down with them."""
    rng = random.Random(7)
    routes = []
    for i in range(300):
        # Random 15 km routes across a 30 km city, many overlapping.
        x, y = rng.uniform(-12000, 12000), rng.uniform(-12000, 12000)
        pts = [(x, y)]
        for _ in range(15):
            ang = rng.uniform(0, 6.283)
            x, y = x + 1000 * math.cos(ang), y + 1000 * math.sin(ang)
            pts.append((x, y))
        routes.append(xy_route(f"R{i}", pts, stop_every=3))
    started = time.perf_counter()
    net = RouteNetwork(routes, proj=DHAKA)
    build_s = time.perf_counter() - started
    pipe = Pipeline(net, Params(), learn=False)
    target = routes[0].variants[0]
    pings = 0
    started = time.perf_counter()
    for dev in range(20):
        for k in range(40):
            s = (dev * 300 + k * 60) % target.length
            lat, lon = target.latlon_at(s)
            t = T0 + 5 * k
            pipe.ingest(Ping(f"d{dev}", t, lat, lon, 10.0), now=t)
            pings += 1
    per_ping_ms = (time.perf_counter() - started) * 1000 / pings
    assert build_s < 5.0
    assert per_ping_ms < 5.0, per_ping_ms
    near = net.routes_near(*target.latlon_at(1000), 500)
    assert routes[0].id in {r.id for r, _ in near}


def test_demo_scenario_on_dhaka_routes_with_bus_picks():
    """The demo simulator runs on the real routes; riders who pick their bus send route_id."""
    from pathlib import Path

    from simulator.synth import build_scenario

    net = RouteNetwork.from_geojson_dir(Path(__file__).resolve().parents[2] / "data" / "routes")
    sc = build_scenario(net, seed=3, window_s=600, hint_share=1.0, fakes=0, route_ids={"ramjan"})
    assert sc.runs and all(r.variant_key.startswith("ramjan:") for r in sc.riders.values())
    assert sc.pings and all(p.route_id == "ramjan" for p in sc.pings)
    none = build_scenario(net, seed=3, window_s=600, fakes=0, route_ids={"ramjan"})
    assert all(p.route_id is None for p in none.pings)


def test_simplified_lines_and_fast_projection_agree_with_full_scan():
    from buskothay.routes import simplify_line

    rng = random.Random(9)
    pts = [(23.78 + i * 1e-5, 90.40 + math.sin(i / 40) * 1e-3 + rng.uniform(-1e-6, 1e-6)) for i in range(2000)]
    simple = simplify_line(pts)
    assert len(simple) < len(pts) / 3 and simple[0] == pts[0] and simple[-1] == pts[-1]
    route = xy_route("S", [DHAKA.to_xy(*p) for p in simple], stop_every=500)
    v = route.variants[0] if route.variants else RouteNetwork([route], proj=DHAKA).routes["S"].variants[0]
    for _ in range(300):
        x, y = rng.uniform(-2000, 2000), rng.uniform(-2000, 2500)
        full = v.project(x, y)
        near = v.project(x, y, max_dist=200)
        if full.offset <= 200:
            assert abs(near.offset - full.offset) < 1e-6 and abs(near.s - full.s) < 1e-6
        else:
            assert near.offset > 200
        s0 = rng.uniform(0, v.length)
        win = v.project(x, y, s_min=s0 - 100, s_max=s0 + 300)
        assert s0 - 100 - 1e-6 <= win.s <= s0 + 300 + 1e-6 or win.s in (0.0, v.length)
