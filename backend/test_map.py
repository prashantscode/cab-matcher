import os
os.environ["DRIVERS_KEY"] = "drivers_test"   # must be set BEFORE importing store/api

import random

import pytest
from fastapi.testclient import TestClient

import simulate
import store
from api import app
from day1_bruteforce import haversine_km

client = TestClient(app)
CENTER = {"lat": 22.7196, "lon": 75.8577}


@pytest.fixture(autouse=True)
def clean_store():
    store.r.delete(store.KEY)
    yield
    store.r.delete(store.KEY)


def put(driver_id, lat, lon):
    assert client.put(f"/drivers/{driver_id}/location", json={"lat": lat, "lon": lon}).status_code == 200


def test_drivers_endpoint_returns_coordinates_inside_the_circle_only():
    put("near", 22.7200, 75.8580)
    put("far", 23.5, 76.5)
    res = client.get("/drivers", params={**CENTER, "radius_km": 2})
    body = res.json()
    assert res.status_code == 200
    assert body["count"] == 1
    d = body["drivers"][0]
    assert d["driver_id"] == "near"
    assert d["lat"] == pytest.approx(22.7200, abs=1e-4)
    assert d["lon"] == pytest.approx(75.8580, abs=1e-4)


def test_drivers_endpoint_respects_limit_and_returns_nearest_first():
    for i in range(10):
        put(f"d{i}", 22.7196 + i * 0.001, 75.8577)
    res = client.get("/drivers", params={**CENTER, "radius_km": 5, "limit": 4})
    body = res.json()
    assert body["count"] == 4
    assert [d["driver_id"] for d in body["drivers"]] == ["d0", "d1", "d2", "d3"]


def test_drivers_endpoint_empty_city():
    res = client.get("/drivers", params={**CENTER})
    assert res.status_code == 200
    assert res.json() == {"count": 0, "drivers": []}


@pytest.mark.parametrize("extra", [
    {"radius_km": 0},
    {"radius_km": -1},
    {"radius_km": 51},
    {"limit": 0},
    {"limit": 1001},
])
def test_drivers_endpoint_rejects_bad_input(extra):
    assert client.get("/drivers", params={**CENTER, **extra}).status_code == 422


def test_map_page_is_served():
    res = client.get("/map/")
    assert res.status_code == 200
    assert "leaflet" in res.text.lower()


def test_existing_driver_route_still_works_next_to_the_new_one():
    put("d1", 22.72, 75.86)
    assert client.get("/drivers/d1").status_code == 200
    assert client.get("/drivers/nobody").status_code == 404


def test_simulation_step_moves_about_the_expected_distance():
    random.seed(5)
    fleet = simulate.make_fleet(30)
    before = [(d["lat"], d["lon"]) for d in fleet]
    simulate.step(fleet)
    expected_km = simulate.SPEED_MPS * simulate.SPEEDUP * simulate.TICK / 1000
    checked = 0
    for (la, lo), d in zip(before, fleet):
        # Drivers right at the edge get turned around, so only check the ones with room to move.
        room = min(simulate.AREA - abs(la - simulate.CENTER_LAT),
                   simulate.AREA - abs(lo - simulate.CENTER_LON))
        if room * simulate.M_PER_DEG < 500:
            continue
        checked += 1
        assert haversine_km(la, lo, d["lat"], d["lon"]) == pytest.approx(expected_km, rel=0.05)
    assert checked >= 10


def test_simulated_drivers_stay_inside_their_area():
    random.seed(6)
    fleet = simulate.make_fleet(50)
    for _ in range(500):
        simulate.step(fleet)
    for d in fleet:
        assert abs(d["lat"] - simulate.CENTER_LAT) <= simulate.AREA + 1e-9
        assert abs(d["lon"] - simulate.CENTER_LON) <= simulate.AREA + 1e-9