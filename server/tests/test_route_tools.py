"""Bulk import from CSV, snapping to roads (with a fake OSRM), and routes from recorded rides."""

import json
from pathlib import Path

import pytest

from buskothay.geo import DHAKA, haversine_m
from buskothay.labelled import parse_trip
from buskothay.route_draft import draft_from_trip, simplify, slug
from buskothay.route_files import RouteFiles
from buskothay.routes import RouteNetwork, load_route_file, route_from_geojson
from tools import import_routes, snap_routes

REPO = Path(__file__).resolve().parents[2]
STOPS = REPO / "data" / "import" / "stops.csv"


def write(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_slug():
    assert slug("Ramjan Paribahan (Uttara)") == "ramjan-paribahan-uttara"
    assert slug("রমজান") == ""


def test_starter_stop_list_loads():
    gaz = import_routes.Gazetteer.from_csv(STOPS)
    assert len(gaz.stops) >= 300
    assert gaz.find("Rampura")[0].id == "rampura-bridge"  # by alias
    assert gaz.find("jatrabary")[0].id == "jatrabari"  # by sound
    assert gaz.find("Diabari")[0].id == "diabari"  # short names must not match by sound (Adabor)
    assert gaz.find("Mirpur 11")[0].id == "mirpur-11"  # numbers are kept apart
    assert gaz.find("মতিঝিল")[0].id == "motijheel"  # by Bangla name
    assert gaz.find("nowhere")[0] is None


def test_import_example_and_problems(tmp_path):
    buses = write(
        tmp_path / "buses.csv",
        "route_id,company,company_bn,other_names,via\n"
        ",Ramjan Paribahan,রমজান পরিবহন,Romjan;Ramzan,Abdullahpur > Airport > Kuril > Badda > Rampura\n"
        "bad,Broken Bus,,,Airport > Nowhere Land\n"
        "short,Short Bus,,,Airport > airport\n",
    )
    out = tmp_path / "routes"
    code = import_routes.main(["--buses", str(buses), "--out", str(out)])
    assert code == 1  # problems were reported
    files = sorted(out.glob("*.geojson"))
    assert [f.name for f in files] == ["route-ramjan-paribahan.geojson"]
    route = load_route_file(files[0])
    assert route.operators[0].name == "Ramjan Paribahan"
    assert route.operators[0].name_bn == "রমজান পরিবহন"
    assert route.aliases == ["Romjan", "Ramzan"]
    assert [s.id for s in route.stops][:2] == ["abdullahpur", "airport"]
    assert not route.snapped
    net = RouteNetwork([route])
    assert [r.id for r, _ in net.search("romjan")] == ["ramjan-paribahan"]
    # The admin's checks accept it too.
    RouteFiles(out).check(json.loads(files[0].read_text(encoding="utf-8")), replacing="ramjan-paribahan")
    # A second run does not overwrite without --force.
    assert import_routes.main(["--buses", str(buses), "--out", str(out)]) == 1
    assert import_routes.main(["--buses", str(buses), "--out", str(out), "--force"]) == 1


def test_shipped_example_imports(tmp_path):
    code = import_routes.main(
        ["--buses", str(REPO / "data" / "import" / "buses.example.csv"), "--out", str(tmp_path / "r")]
    )
    assert code == 0
    assert len(list((tmp_path / "r").glob("*.geojson"))) == 2


def fake_osrm(offset_m: float = 20.0):
    """An OSRM stand-in: the 'road' is the straight path shifted north by offset_m."""
    calls = []

    def fetch(url: str) -> dict:
        calls.append(url)
        coords = url.split("/driving/")[1].split("?")[0].split(";")
        pts = [tuple(map(float, c.split(","))) for c in coords]  # lon, lat
        shifted = []
        for lon, lat in pts:
            x, y = DHAKA.to_xy(lat, lon)
            la, lo = DHAKA.to_latlon(x, y + offset_m)
            shifted.append([lo, la])
        line = []
        for a, b in zip(shifted, shifted[1:]):
            for k in range(4):
                line.append([a[0] + (b[0] - a[0]) * k / 4, a[1] + (b[1] - a[1]) * k / 4])
        line.append(shifted[-1])
        return {
            "code": "Ok",
            "routes": [{"geometry": {"coordinates": line}, "distance": 1000.0}],
            "waypoints": [{"location": p} for p in shifted],
        }

    fetch.calls = calls  # type: ignore[attr-defined]
    return fetch


def test_snap_moves_line_and_stops_onto_the_road(tmp_path):
    buses = write(
        tmp_path / "b.csv",
        "route_id,company,company_bn,other_names,via\n"
        "long,Long Bus,,,"
        + " > ".join(
            [
                "Abdullahpur", "Uttara", "Airport", "Khilkhet", "Kuril", "Natun Bazar", "Badda", "Rampura",
                "Malibagh", "Mouchak", "Shantinagar", "Kakrail", "Paltan", "Gulistan", "Sayedabad", "Jatrabari",
            ]
        )
        + "\n",
    )  # fmt: skip
    out = tmp_path / "routes"
    import_routes.main(["--buses", str(buses), "--out", str(out)])
    path = next(out.glob("*.geojson"))
    before = load_route_file(path)
    fetch = fake_osrm(20.0)
    snap_routes.MAX_WAYPOINTS = 6  # force several pieces
    try:
        assert snap_routes.main(["--dir", str(out), "--pause", "0"], fetch=fetch) == 0
    finally:
        snap_routes.MAX_WAYPOINTS = 25
    assert len(fetch.calls) == 3  # 16 stops in pieces of 6 overlapping by 1
    after = load_route_file(path)
    assert after.snapped
    raw_line = json.loads(path.read_text(encoding="utf-8"))["features"][0]["geometry"]["coordinates"]
    assert len(raw_line) > len(before.coords_latlon)  # the file holds the full road line
    for old, new in zip(sorted(before.stops, key=lambda s: s.id), sorted(after.stops, key=lambda s: s.id)):
        assert 15 <= haversine_m(old.lat, old.lon, new.lat, new.lon) <= 25
    RouteNetwork([after])  # stops sit on the new line
    # Already snapped: nothing to do the second time.
    assert snap_routes.main(["--dir", str(out), "--pause", "0"], fetch=fake_osrm()) == 0


def test_snap_leaves_far_stops_and_survives_errors(tmp_path):
    out = tmp_path / "routes"
    out.mkdir()
    src = REPO / "data" / "sample-routes" / "route-a.geojson"
    (out / "route-a.geojson").write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    warnings = snap_routes.snap_route_file(out / "route-a.geojson", fake_osrm(60.0), pause_s=0)
    assert warnings == []
    # A 'road' 300 m away: the stops still go onto it (so the route stays
    # valid), and each long move is reported for checking.
    warnings = snap_routes.snap_route_file(out / "route-a.geojson", fake_osrm(300.0), pause_s=0)
    assert warnings and all("moved" in w for w in warnings)
    RouteNetwork([load_route_file(out / "route-a.geojson")])
    original = (out / "route-a.geojson").read_text(encoding="utf-8")

    def broken(url):
        return {"code": "NoRoute", "message": "Impossible route"}

    assert snap_routes.main(["--dir", str(out), "--all", "--pause", "0"], fetch=broken) == 1
    assert (out / "route-a.geojson").read_text(encoding="utf-8") == original


# ------------------------------------------------------------ rides -> routes
def ride_text(bus_name="Ramjan Paribahan", label="bus"):
    lines = [json.dumps({"type": "meta", "version": 1, "label": label, "bus_name": bus_name, "started": 1802224800000})]
    for i in range(120):
        lat, lon = DHAKA.to_latlon(i * 25.0, (i * 25.0) ** 0.5)  # a gentle curve
        lines.append(json.dumps({"type": "fix", "ts": 1802224800000 + i * 5000, "lat": lat, "lon": lon, "accuracy_m": 8}))
        if i in (30, 31, 70):
            lines.append(json.dumps({"type": "stop", "ts": 1802224800000 + i * 5000 + 1, "lat": lat, "lon": lon}))
    lines.append(json.dumps({"type": "end", "ts": 1802225400000}))
    return "\n".join(lines)


def test_labelled_bus_name():
    trip = parse_trip(ride_text())
    assert trip.bus_name == "Ramjan Paribahan"
    assert trip.summary()["bus_name"] == "Ramjan Paribahan"
    with pytest.raises(ValueError):
        parse_trip(ride_text(bus_name="x" * 61))


def test_simplify_keeps_shape_with_fewer_points():
    pts = [DHAKA.to_latlon(i * 10.0, 0.0) for i in range(100)] + [DHAKA.to_latlon(990.0, i * 10.0) for i in range(1, 50)]
    out = simplify(pts, 5.0)
    assert len(out) == 3 and out[0] == pts[0] and out[-1] == pts[-1]


def test_draft_from_trip_is_a_valid_route(tmp_path):
    trip = parse_trip(ride_text(), name="20270210-bus-abcd1234")
    fc = draft_from_trip(trip)
    route = route_from_geojson(fc)
    assert route.id == "ramjan-paribahan"
    assert route.operators[0].name == "Ramjan Paribahan"
    assert len(route.coords_latlon) < 120
    assert [s.name for s in route.stops] == ["Stop 1", "Stop 2", "Stop 3", "Stop 4"]  # start, 2 taps (30/31 merge), end
    files = RouteFiles(tmp_path)
    (tmp_path / "x.geojson").write_text(
        (REPO / "data" / "sample-routes" / "route-a.geojson").read_text(encoding="utf-8"), encoding="utf-8"
    )
    files.save(fc, replacing=None)
    assert "ramjan-paribahan" in RouteNetwork.from_geojson_dir(tmp_path).routes
    with pytest.raises(ValueError):
        draft_from_trip(parse_trip(ride_text(label="rickshaw")))


def test_dhaka_bus_routes_load_and_search():
    net = RouteNetwork.from_geojson_dir(REPO / "data" / "routes")
    assert len(net.routes) >= 180
    assert [r.id for r, _ in net.search("romjan")][0] == "ramjan"
    ramjan = net.routes["ramjan"]
    assert ramjan.operators[0].name_bn and ramjan.stops[0].name == "Gabtoli"
    assert all(r.operators for r in net.routes.values())
