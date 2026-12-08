"""API tests; skipped when FastAPI is not installed (pip install -r requirements-dev.txt)."""

import time
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from buskothay.api.main import create_app  # noqa: E402
from buskothay.config import Settings  # noqa: E402

ROUTES_DIR = Path(__file__).resolve().parents[2] / "data" / "sample-routes"


@pytest.fixture()
def client(tmp_path):
    settings = Settings(routes_dir=ROUTES_DIR, data_dir=tmp_path, broadcast_interval_s=0.05)
    with TestClient(create_app(settings)) as c:
        yield c


def pings_along_route_a(client, n=20, dev="api-test"):
    detail = client.get("/routes/A").json()
    stops = detail["stops"]["0"]
    a, b = stops[0], stops[1]
    now = time.time()
    out = []
    for i in range(n):
        f = i / (n - 1)
        out.append(
            {
                "device_id": dev,
                "ts": now - (n - i) * 5,
                "lat": a["lat"] + f * (b["lat"] - a["lat"]),
                "lon": a["lon"] + f * (b["lon"] - a["lon"]),
                "accuracy_m": 8,
            }
        )
    return out


def test_web_app_is_served(client):
    page = client.get("/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert '<link rel="manifest"' in page.text and "/app/app.js" in page.text
    for path, kind in [
        ("/app/app.js", "javascript"),
        ("/app/ride.js", "javascript"),
        ("/app/manifest.webmanifest", "manifest+json"),
        ("/app/icons/icon-512.png", "image/png"),
        ("/sw.js", "javascript"),
    ]:
        r = client.get(path)
        assert r.status_code == 200 and kind in r.headers["content-type"], path
    assert client.get("/sw.js").headers["service-worker-allowed"] == "/"
    assert client.get("/app/../main.py").status_code == 404
    assert client.get("/app/nothing.js").status_code == 404
    manifest = client.get("/app/manifest.webmanifest").json()
    assert manifest["display"] == "standalone" and {"192x192", "512x512"} <= {i["sizes"] for i in manifest["icons"]}
    model = client.get("/ride-model").json()
    assert model["features"][0] == "mean_speed"


def test_status_page(client):
    page = client.get("/status")
    assert page.status_code == 200
    assert "text/html" in page.headers["content-type"]
    assert "BusKothay server is running" in page.text
    assert "/routes/A/buses" in page.text


def test_health_and_routes(client):
    health = client.get("/health").json()
    assert health["status"] == "ok" and health["demo"] is False
    routes = client.get("/routes").json()
    assert {r["id"] for r in routes} == {"A", "B", "C"}
    detail = client.get("/routes/A").json()
    assert detail["geometry"]["type"] == "LineString"
    assert detail["stops"]["1"][0]["id"] == "motijheel"
    assert client.get("/routes/Z").status_code == 404
    assert client.get("/routes/A/stops", params={"direction": 1}).json()[0]["id"] == "motijheel"
    assert client.get("/routes/A/stops", params={"direction": 2}).status_code == 422


def test_stops(client):
    stops = {s["id"]: s for s in client.get("/stops").json()}
    assert stops["farmgate"]["routes"] == ["A", "B", "C"]
    eta = client.get("/stops/farmgate/eta").json()
    assert eta["stop"]["name"] == "Farmgate" and eta["arrivals"] == []
    assert client.get("/stops/nowhere/eta").status_code == 404


def test_post_pings_and_buses(client):
    acks = client.post("/pings", json=pings_along_route_a(client)).json()
    assert all(a["ok"] for a in acks)
    assert acks[-1]["route_id"] == "A"
    buses = client.get("/routes/A/buses").json()["buses"]
    assert len(buses) >= 1
    bad = client.post("/pings", json=[{"device_id": "x"}, {"device_id": "y", "ts": 1, "lat": 1, "lon": 1}]).json()
    assert bad[0]["reason"] == "bad_format"
    assert bad[1]["ok"] is False
    assert client.post("/pings", content=b"not json", headers={"content-type": "application/json"}).status_code == 400
    assert client.get("/admin/stats").json()["counters"]["received"] >= 20


def test_websocket_ingest(client):
    with client.websocket_connect("/ws/ingest") as ws:
        ws.send_json(pings_along_route_a(client, dev="ws-test")[0])
        ack = ws.receive_json()
        assert ack["ok"] is True
        ws.send_text("{oops")
        assert ws.receive_json()["reason"] == "bad_json"
        ws.send_json(pings_along_route_a(client, dev="ws-test-2"))
        assert len(ws.receive_json()) == 20


def test_websocket_route_updates(client):
    with client.websocket_connect("/ws/routes/A") as ws:
        first = ws.receive_json()
        assert first["type"] == "buses" and first["route_id"] == "A"
        client.post("/pings", json=pings_along_route_a(client, dev="viewer-test"))
        update = ws.receive_json()  # pushed by the broadcast loop
        assert update["route_id"] == "A"


def test_labelled_trip_upload(client):
    lines = [
        '{"type":"meta","version":1,"label":"bus","route_id":"A","started":1802224800000}',
        '{"type":"fix","ts":1802224805000,"lat":23.8069,"lon":90.3687,"accuracy_m":8,"speed_mps":0}',
        '{"type":"fix","ts":1802224810000,"lat":23.8060,"lon":90.3690,"accuracy_m":8,"speed_mps":6.5}',
        '{"type":"stop","ts":1802224812000,"lat":23.8060,"lon":90.3690}',
        '{"type":"end","ts":1802224815000}',
    ]
    r = client.post("/labelled-trips", content="\n".join(lines).encode(), headers={"content-type": "application/x-ndjson"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] and body["label"] == "bus" and body["fixes"] == 2 and body["stops"] == 1
    listed = client.get("/labelled-trips").json()
    assert [t["id"] for t in listed] == [body["id"]]
    download = client.get(f"/labelled-trips/{body['id']}")
    assert download.status_code == 200 and download.text.startswith('{"type":"meta"')
    assert client.get("/labelled-trips/../../etc").status_code == 404
    bad = client.post("/labelled-trips", content=b'{"type":"fix"}')
    assert bad.status_code == 400 and "meta" in bad.json()["detail"]


def test_search_near_and_eta_to_me(client):
    found = client.get("/search", params={"q": "demo paribahan a"}).json()["routes"]
    assert found[0]["id"] == "A" and found[0]["operators"][0]["name"] == "Demo Paribahan A"
    assert {r["id"] for r in client.get("/search", params={"q": "farmgate"}).json()["routes"]} == {"A", "B", "C"}
    assert client.get("/search", params={"q": ""}).status_code == 422

    detail = client.get("/routes/A").json()
    stops = detail["stops"]["0"]
    far = stops[5]  # a place ahead of the riders, on route A
    client.post("/pings", json=pings_along_route_a(client, n=20))
    near = client.get("/near", params={"lat": far["lat"], "lon": far["lon"], "radius_m": 300}).json()
    ids = [r["id"] for r in near["routes"]]
    assert "A" in ids
    a = next(r for r in near["routes"] if r["id"] == "A")
    assert a["walk_m"] < 50 and {d["direction"] for d in a["directions"]} == {0, 1}

    eta = client.get("/routes/A/eta-to", params={"lat": far["lat"], "lon": far["lon"]}).json()
    assert eta["id"] == "A" and eta["live_buses"] >= 1
    coming = [b for d in eta["directions"] for b in d["buses"]]
    assert coming and coming[0]["eta_s"] > 0 and coming[0]["distance_m"] > 0
    assert eta["next_eta_s"] == min(b["eta_s"] for b in coming)
    assert client.get("/routes/nope/eta-to", params={"lat": 23.8, "lon": 90.4}).status_code == 404
    assert client.get("/near", params={"lat": 23.8}).status_code == 422


def test_ping_with_route_hint(client):
    pings = pings_along_route_a(client, n=12, dev="hinted")
    for p in pings:
        p["route_id"] = "A"
    acks = client.post("/pings", json=pings).json()
    assert all(a["ok"] for a in acks)
    assert acks[-1]["route_id"] == "A"
    bad = client.post("/pings", json={**pings[0], "route_id": 7}).json()
    assert bad[0]["reason"] == "bad_format"


def test_network_download(client):
    net = client.get("/network").json()["routes"]
    assert {r["id"] for r in net} == {"A", "B", "C"}
    a = next(r for r in net if r["id"] == "A")
    assert len(a["line"]) >= 2 and len(a["stops"]) >= 2 and 23 < a["line"][0][0] < 24
    summary = client.get("/routes").json()[0]
    assert "to_bn" in summary["directions"][0]


def test_all_buses_endpoint(client):
    assert client.get("/buses").json() == {"count": 0, "buses": []}
    client.post("/pings", json=pings_along_route_a(client, n=20, dev="city"))
    data = client.get("/buses").json()
    assert data["count"] == len(data["buses"]) >= 1
    assert {"route_id", "lat", "lon", "confirmed"} <= set(data["buses"][0])
