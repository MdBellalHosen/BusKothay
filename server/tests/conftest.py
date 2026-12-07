from __future__ import annotations

from pathlib import Path

import pytest

from buskothay.geo import DHAKA
from buskothay.routes import Route, RouteNetwork, Stop

REPO = Path(__file__).resolve().parents[2]
ROUTES_DIR = REPO / "data" / "sample-routes"


@pytest.fixture(scope="session")
def network() -> RouteNetwork:
    """The three sample Dhaka routes shipped in data/sample-routes."""
    return RouteNetwork.from_geojson_dir(ROUTES_DIR)


def xy_route(route_id: str, points_xy: list[tuple[float, float]], stop_every: int = 1) -> Route:
    """Build a route from points in local metres (handy for exact tests)."""
    coords = [DHAKA.to_latlon(x, y) for x, y in points_xy]
    stops = [
        Stop(id=f"{route_id.lower()}{i}", name=f"{route_id}{i}", name_bn="", lat=lat, lon=lon)
        for i, (lat, lon) in enumerate(coords)
        if i % stop_every == 0 or i == len(coords) - 1
    ]
    return Route(id=route_id, name=route_id, name_bn="", color="#000", coords_latlon=coords, stops=stops)


@pytest.fixture()
def y_network() -> RouteNetwork:
    """Two routes that share 2 km of road, then split at a 90 degree angle.

    X: (0,0) -> (2000,0) -> (2000,2000)   (turns north)
    Y: (0,0) -> (2000,0) -> (4000,0)      (goes straight on)
    """
    x = xy_route("X", [(0, 0), (1000, 0), (2000, 0), (2000, 1000), (2000, 2000)])
    y = xy_route("Y", [(0, 0), (1000, 0), (2000, 0), (3000, 0), (4000, 0)])
    return RouteNetwork([x, y], proj=DHAKA)
