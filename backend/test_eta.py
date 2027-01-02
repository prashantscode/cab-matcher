import os
os.environ["DRIVERS_KEY"] = "drivers_test"

import pytest
from fastapi.testclient import TestClient

import eta
import store
from api import app
from eta import CENTER

client = TestClient(app)
KM_LON = 1 / 102.6          # degrees of longitude per km at Indore's latitude (about)


@pytest.fixture(autouse=True)
def setup():
    def wipe():
        store.r.delete(store.KEY)
        for key in store.r.scan_iter(f"{store.KEY}:*"):
            store.r.delete(key)
    wipe()
    yield
    wipe()


def put(driver_id, lat, lon):
    assert client.put(f"/drivers/{driver_id}/location", json={"lat": lat, "lon": lon}).status_code == 200


def east(km):
    return CENTER[0], CENTER[1] + km * KM_LON


def scenario():
    """Rider 2 km east of the centre. near_slow is 1.0 km away but in the slow zone (towards the
    centre); far_fast is 1.15 km away but in the faster outer zone."""
    rider = east(2.0)
    put("near_slow", *east(1.0))
    put("far_fast", *east(3.15))
    return rider


# ---- the ETA model on its own

def test_speed_is_slowest_at_the_centre_and_capped_outside():
    assert eta.speed_kmh(*CENTER) == pytest.approx(eta.SLOW_KMH)
    assert eta.speed_kmh(*east(5)) == pytest.approx(eta.FAST_KMH, rel=0.02)
    assert eta.speed_kmh(*east(20)) == eta.FAST_KMH
    assert eta.speed_kmh(*east(1)) < eta.speed_kmh(*east(3))


def test_eta_is_zero_on_the_spot_and_grows_with_distance():
    assert eta.eta_minutes(*east(2), *east(2)) == 0
    assert eta.eta_minutes(*east(2.5), *east(2)) < eta.eta_minutes(*east(3), *east(2))


def test_eta_matches_a_hand_calculation():
    # driver and rider both at the centre, 1 km apart along the road: 1.3 km at 15-ish km/h
    km = eta.haversine_km(*CENTER, *east(1.0))
    speed = (eta.speed_kmh(*CENTER) + eta.speed_kmh(*east(1.0))) / 2
    assert eta.eta_minutes(*CENTER, *east(1.0)) == pytest.approx(km * 1.3 / speed * 60)


def test_the_scenario_really_separates_distance_from_eta():
    rider = east(2.0)
    d_near = eta.haversine_km(*east(1.0), *rider)
    d_far = eta.haversine_km(*east(3.15), *rider)
    assert d_near < d_far                                              # nearest by distance ...
    assert eta.eta_minutes(*east(3.15), *rider) < eta.eta_minutes(*east(1.0), *rider)   # ... is not soonest


# ---- the API

def test_default_order_is_still_by_distance_and_has_no_eta():
    lat, lon = scenario()
    body = client.get("/nearest", params={"lat": lat, "lon": lon, "k": 2}).json()
    assert [d["driver_id"] for d in body["drivers"]] == ["near_slow", "far_fast"]
    assert all(d["eta_min"] is None for d in body["drivers"])


def test_sort_eta_puts_the_soonest_driver_first_and_reports_minutes():
    lat, lon = scenario()
    body = client.get("/nearest", params={"lat": lat, "lon": lon, "k": 2, "sort": "eta"}).json()
    assert [d["driver_id"] for d in body["drivers"]] == ["far_fast", "near_slow"]
    etas = [d["eta_min"] for d in body["drivers"]]
    assert etas == sorted(etas) and all(e > 0 for e in etas)
    assert body["drivers"][0]["distance_km"] > body["drivers"][1]["distance_km"]   # farther but sooner


def test_sort_eta_skips_busy_drivers_and_respects_k():
    lat, lon = scenario()
    put("third", *east(2.4))
    client.post("/bookings", json={"lat": lat, "lon": lon}, params={"sort": "eta"})        # books the soonest
    body = client.get("/nearest", params={"lat": lat, "lon": lon, "k": 1, "sort": "eta"}).json()
    assert body["found"] == 1 and body["drivers"][0]["driver_id"] not in store_busy()


def store_busy():
    return {k.rsplit(":", 1)[1] for k in store.r.scan_iter(f"{store.KEY}:busy:*")}


def test_available_only_false_includes_busy_drivers_in_eta_order():
    lat, lon = scenario()
    client.post("/bookings", json={"lat": lat, "lon": lon}, params={"sort": "eta"})
    body = client.get("/nearest", params={"lat": lat, "lon": lon, "k": 2, "sort": "eta", "available_only": "false"}).json()
    assert [d["driver_id"] for d in body["drivers"]] == ["far_fast", "near_slow"]


def test_no_drivers_gives_an_empty_list():
    body = client.get("/nearest", params={"lat": 22.7, "lon": 75.8, "sort": "eta"}).json()
    assert body["found"] == 0 and body["drivers"] == []


def test_bad_sort_value_is_rejected():
    assert client.get("/nearest", params={"lat": 22.7, "lon": 75.8, "sort": "fastest"}).status_code == 422


def test_booking_by_eta_takes_the_soonest_driver_and_returns_its_eta():
    lat, lon = scenario()
    res = client.post("/bookings", json={"lat": lat, "lon": lon}, params={"sort": "eta"})
    assert res.status_code == 201
    booking = res.json()
    assert booking["driver_id"] == "far_fast" and booking["eta_min"] > 0
    assert client.get(f"/bookings/{booking['booking_id']}").json()["eta_min"] == booking["eta_min"]


def test_booking_by_default_still_takes_the_nearest_by_distance():
    lat, lon = scenario()
    booking = client.post("/bookings", json={"lat": lat, "lon": lon}).json()
    assert booking["driver_id"] == "near_slow" and booking["eta_min"] is None


def test_eta_booking_never_double_books_under_a_race():
    from concurrent.futures import ThreadPoolExecutor
    lat, lon = east(2.0)
    for i in range(5):
        put(f"d{i}", lat + 0.001 * i, lon)
    with ThreadPoolExecutor(30) as pool:
        codes = list(pool.map(lambda _: client.post("/bookings", json={"lat": lat, "lon": lon}, params={"sort": "eta"}), range(30)))
    ok = [c.json()["driver_id"] for c in codes if c.status_code == 201]
    assert len(ok) == 5 and len(set(ok)) == 5
    assert sum(c.status_code == 404 for c in codes) == 25
