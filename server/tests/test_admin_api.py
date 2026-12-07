"""Admin API tests; skipped when FastAPI is not installed."""

import json
import shutil
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")

from fastapi.testclient import TestClient  # noqa: E402

from buskothay.api.main import create_app  # noqa: E402
from buskothay.config import Settings  # noqa: E402

ROUTES_DIR = Path(__file__).resolve().parents[2] / "data" / "sample-routes"
TOKEN = "test-token"


@pytest.fixture()
def admin(tmp_path):
    routes = tmp_path / "routes"
    shutil.copytree(ROUTES_DIR, routes)
    settings = Settings(routes_dir=routes, data_dir=tmp_path / "data", broadcast_interval_s=0.05, admin_token=TOKEN)
    with TestClient(create_app(settings)) as c:
        c.routes_dir = routes
        yield c


H = {"X-Admin-Token": TOKEN}


def test_page_and_script_are_served(admin):
    page = admin.get("/admin")
    assert page.status_code == 200 and "BusKothay admin" in page.text
    js = admin.get("/admin/admin.js")
    assert js.status_code == 200 and "buildFeatureCollection" in js.text


def test_token_is_required_for_changes(admin):
    fc = admin.get("/admin/routes/A/geojson").json()
    assert admin.put("/admin/routes/A", json=fc).status_code == 401
    assert admin.put("/admin/routes/A", json=fc, headers={"X-Admin-Token": "wrong"}).status_code == 401
    assert admin.post("/admin/login", headers=H).json() == {"ok": True}


def test_edit_route_and_reload(admin):
    fc = admin.get("/admin/routes/A/geojson").json()
    fc["features"][0]["properties"]["name"] = "Mirpur 10 - Motijheel (edited)"
    r = admin.put("/admin/routes/A", json=fc, headers=H)
    assert r.status_code == 200, r.text
    assert admin.get("/routes/A").json()["name"].endswith("(edited)")
    saved = json.loads((admin.routes_dir / "route-a.geojson").read_text())
    assert saved["features"][0]["properties"]["name"].endswith("(edited)")


def test_bad_routes_are_refused(admin):
    fc = admin.get("/admin/routes/A/geojson").json()
    stop = next(f for f in fc["features"] if f["properties"]["kind"] == "stop")
    stop["geometry"]["coordinates"] = [90.30, 23.70]  # kilometres off the line
    r = admin.put("/admin/routes/A", json=fc, headers=H)
    assert r.status_code == 400 and "from route" in r.json()["detail"]
    fc2 = admin.get("/admin/routes/B/geojson").json()
    assert admin.put("/admin/routes/A", json=fc2, headers=H).status_code == 400  # id mismatch
    assert admin.put("/admin/routes/Z", json=fc2, headers=H).status_code == 404
    assert admin.put("/admin/routes/A", content=b"[]", headers=H).status_code == 400


def test_create_and_delete_route(admin):
    new = {
        "type": "FeatureCollection",
        "features": [
            {"type": "Feature", "properties": {"kind": "route", "id": "D", "name": "Test", "name_bn": "", "color": "#8E24AA"},
             "geometry": {"type": "LineString", "coordinates": [[90.40, 23.80], [90.41, 23.80]]}},
            {"type": "Feature", "properties": {"kind": "stop", "id": "d-one", "name": "One"},
             "geometry": {"type": "Point", "coordinates": [90.40, 23.80]}},
            {"type": "Feature", "properties": {"kind": "stop", "id": "d-two", "name": "Two"},
             "geometry": {"type": "Point", "coordinates": [90.41, 23.80]}},
        ],
    }
    r = admin.post("/admin/routes", json=new, headers=H)
    assert r.status_code == 200, r.text
    assert "D" in {x["id"] for x in admin.get("/routes").json()}
    assert admin.post("/admin/routes", json=new, headers=H).status_code == 400  # exists
    assert admin.delete("/admin/routes/D", headers=H).json() == {"ok": True}
    assert "D" not in {x["id"] for x in admin.get("/routes").json()}
    assert admin.delete("/admin/routes/D", headers=H).status_code == 404


def test_route_draft_from_recorded_ride(admin):
    lines = [json.dumps({"type": "meta", "version": 1, "label": "bus", "bus_name": "Test Paribahan", "started": 1802224800000})]
    for i in range(60):
        lines.append(
            json.dumps({"type": "fix", "ts": 1802224800000 + i * 5000, "lat": 23.80 - i * 0.0005, "lon": 90.40, "accuracy_m": 8})
        )
    trip = admin.post("/labelled-trips", content="\n".join(lines)).json()
    assert trip["bus_name"] == "Test Paribahan"
    fc = admin.get(f"/admin/labelled-trips/{trip['id']}/route-draft").json()
    props = fc["features"][0]["properties"]
    assert props["id"] == "test-paribahan" and props["operators"][0]["name"] == "Test Paribahan"
    saved = admin.post("/admin/routes", json=fc, headers=H)
    assert saved.status_code == 200, saved.text
    assert "test-paribahan" in {r["id"] for r in admin.get("/routes").json()}
    assert admin.get("/admin/labelled-trips/nope-nope-nope/route-draft").status_code == 404
