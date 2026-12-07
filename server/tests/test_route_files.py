import json
import shutil
from pathlib import Path

import pytest

from buskothay.route_files import RouteFiles

ROUTES_DIR = Path(__file__).resolve().parents[2] / "data" / "sample-routes"


@pytest.fixture()
def files(tmp_path):
    shutil.copytree(ROUTES_DIR, tmp_path / "routes")
    return RouteFiles(tmp_path / "routes")


def test_read_and_resave_unchanged(files):
    fc = files.read("B")
    assert fc is not None
    route = files.save(fc, replacing="B")
    assert route.id == "B" and len(route.stops) == 9


def test_validation_messages(files):
    fc = files.read("C")
    bad = json.loads(json.dumps(fc))
    bad["features"] = [f for f in bad["features"] if f["properties"]["kind"] == "route"]
    with pytest.raises(ValueError, match="at least 2 stops"):
        files.check(bad, replacing="C")
    dup = json.loads(json.dumps(fc))
    dup["features"][2]["properties"]["id"] = dup["features"][1]["properties"]["id"]
    with pytest.raises(ValueError, match="used twice"):
        files.check(dup, replacing="C")
    caps = json.loads(json.dumps(fc))
    caps["features"][1]["properties"]["id"] = "Bad Id"
    with pytest.raises(ValueError, match="lowercase"):
        files.check(caps, replacing="C")


def test_cannot_delete_last_route(tmp_path):
    (tmp_path / "r").mkdir()
    shutil.copy(ROUTES_DIR / "route-a.geojson", tmp_path / "r" / "route-a.geojson")
    with pytest.raises(ValueError, match="last route"):
        RouteFiles(tmp_path / "r").delete("A")
