import os
os.environ["DRIVERS_KEY"] = "drivers_test"   # must be set BEFORE importing store/api

import random

import pytest
from fastapi.testclient import TestClient

import store
from api import app
from day1_bruteforce import make_drivers, nearest_drivers

client = TestClient(app)
GOOD = {"lat": 22.72, "lon": 75.86}


@pytest.fixture(autouse=True)
def clean_store():
    """Every test starts and ends with an empty test key (never touches 'drivers')."""
    store.r.delete(store.KEY)
    yield
    store.r.delete(store.KEY)


def test_health_and_timing_header():
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}
    assert "x-process-time-ms" in res.headers


def test_update_then_get():
    assert client.put("/drivers/d1/location", json=GOOD).status_code == 200
    got = client.get("/drivers/d1").json()
    assert got["driver_id"] == "d1"
    assert got["lat"] == pytest.approx(22.72, abs=1e-4)
    assert got["lon"] == pytest.approx(75.86, abs=1e-4)


def test_update_moves_driver_instead_of_duplicating():
    client.put("/drivers/d1/location", json=GOOD)
    client.put("/drivers/d1/location", json={"lat": 22.73, "lon": 75.87})
    assert store.r.zcard(store.KEY) == 1
    assert client.get("/drivers/d1").json()["lat"] == pytest.approx(22.73, abs=1e-4)


def test_nearest_is_sorted_and_respects_k():
    for i in range(10):
        client.put(f"/drivers/d{i}/location", json={"lat": 22.7196 + i * 0.001, "lon": 75.8577})
    res = client.get("/nearest", params={"lat": 22.7196, "lon": 75.8577, "k": 3})
    body = res.json()
    assert res.status_code == 200
    assert body["found"] == 3
    assert [d["driver_id"] for d in body["drivers"]] == ["d0", "d1", "d2"]
    dists = [d["distance_km"] for d in body["drivers"]]
    assert dists == sorted(dists)


def test_nearest_with_no_drivers_returns_empty_list():
    res = client.get("/nearest", params={"lat": 22.7, "lon": 75.8})
    assert res.status_code == 200
    assert res.json()["found"] == 0
    assert res.json()["drivers"] == []


@pytest.mark.parametrize("params", [
    {"lat": 91, "lon": 75.8},
    {"lat": 22.7, "lon": 181},
    {"lat": 22.7, "lon": 75.8, "k": 0},
    {"lat": 22.7, "lon": 75.8, "k": 51},
    {"lat": "abc", "lon": 75.8},
    {"lon": 75.8},
])
def test_nearest_rejects_bad_input(params):
    assert client.get("/nearest", params=params).status_code == 422


@pytest.mark.parametrize("body", [
    {"lat": 90, "lon": 75.8},     # a valid latitude, but beyond what Redis can store
    {"lat": 22.7, "lon": 200},
    {"lat": 22.7},
    {},
])
def test_update_rejects_bad_body(body):
    assert client.put("/drivers/d1/location", json=body).status_code == 422


def test_rejects_bad_driver_id():
    assert client.put("/drivers/bad.id/location", json=GOOD).status_code == 422


def test_delete_driver():
    client.put("/drivers/d1/location", json=GOOD)
    assert client.delete("/drivers/d1").status_code == 204
    assert client.get("/drivers/d1").status_code == 404
    assert client.delete("/drivers/d1").status_code == 404


def test_matches_bruteforce_ground_truth():
    random.seed(7)
    drivers = make_drivers(500)
    for d in drivers:
        store.set_location(str(d["id"]), d["lat"], d["lon"])
    for _ in range(30):
        lat = 22.7196 + random.uniform(-0.1, 0.1)
        lon = 75.8577 + random.uniform(-0.1, 0.1)
        truth = [str(i) for _, i in nearest_drivers(drivers, lat, lon, k=5)]
        body = client.get("/nearest", params={"lat": lat, "lon": lon, "k": 5}).json()
        assert [d["driver_id"] for d in body["drivers"]] == truth