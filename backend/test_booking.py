import os
os.environ["DRIVERS_KEY"] = "drivers_test"   # must be set BEFORE importing store/api

from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import store
from api import app

client = TestClient(app)
RIDER = {"lat": 22.7196, "lon": 75.8577}


@pytest.fixture(autouse=True)
def clean_store():
    def wipe():
        store.r.delete(store.KEY)
        for key in store.r.scan_iter(f"{store.KEY}:*"):
            store.r.delete(key)
    wipe()
    yield
    wipe()


def put(driver_id, lat, lon):
    assert client.put(f"/drivers/{driver_id}/location", json={"lat": lat, "lon": lon}).status_code == 200


def line_of_drivers(n):
    """n drivers in a line going north from the rider: d0 is the closest."""
    for i in range(n):
        put(f"d{i}", RIDER["lat"] + 0.001 * (i + 1), RIDER["lon"])


def book():
    return client.post("/bookings", json=RIDER)


# ---------------------------------------------------------------- booking basics

def test_booking_gives_the_nearest_free_driver_and_marks_it_busy():
    line_of_drivers(3)
    res = book()
    body = res.json()
    assert res.status_code == 201
    assert body["driver_id"] == "d0"
    assert body["status"] == "assigned"
    assert len(body["booking_id"]) == 12
    assert body["distance_km"] == pytest.approx(0.111, abs=0.01)
    assert store.r.get(f"{store.KEY}:busy:d0") == body["booking_id"]
    assert client.get(f"/bookings/{body['booking_id']}").json() == body


def test_second_rider_gets_the_next_driver_not_the_same_one():
    line_of_drivers(3)
    first, second = book().json(), book().json()
    assert (first["driver_id"], second["driver_id"]) == ("d0", "d1")


def test_no_drivers_at_all_is_a_404():
    res = book()
    assert res.status_code == 404
    assert res.json()["detail"] == "No drivers available"


def test_when_everybody_is_busy_the_next_booking_is_a_404():
    line_of_drivers(2)
    assert book().status_code == 201 and book().status_code == 201
    assert book().status_code == 404


def test_booking_rejects_impossible_coordinates():
    assert client.post("/bookings", json={"lat": 999, "lon": 75.8}).status_code == 422
    assert client.post("/bookings", json={"lat": 22.7}).status_code == 422


def test_a_busy_driver_expires_by_itself():
    line_of_drivers(1)
    book()
    ttl = store.r.ttl(f"{store.KEY}:busy:d0")
    assert 0 < ttl <= store.BUSY_TTL_SECONDS


# ---------------------------------------------------------------- who counts as available

def test_nearest_skips_busy_drivers_unless_asked_not_to():
    line_of_drivers(4)
    book()                                                   # d0 is now busy
    free = client.get("/nearest", params={**RIDER, "k": 2}).json()
    assert [d["driver_id"] for d in free["drivers"]] == ["d1", "d2"]
    everyone = client.get("/nearest", params={**RIDER, "k": 2, "available_only": "false"}).json()
    assert [d["driver_id"] for d in everyone["drivers"]] == ["d0", "d1"]


def test_nearest_looks_further_out_when_the_closest_drivers_are_all_busy():
    line_of_drivers(40)
    for i in range(30):
        store.r.set(f"{store.KEY}:busy:d{i}", "x", ex=60)
    got = client.get("/nearest", params={**RIDER, "k": 3}).json()
    assert [d["driver_id"] for d in got["drivers"]] == ["d30", "d31", "d32"]


def test_map_endpoint_flags_busy_drivers():
    line_of_drivers(2)
    book()
    drivers = client.get("/drivers", params={**RIDER, "radius_km": 5}).json()["drivers"]
    assert {d["driver_id"]: d["busy"] for d in drivers} == {"d0": True, "d1": False}


# ---------------------------------------------------------------- finishing a booking

def test_completing_a_booking_frees_the_driver():
    line_of_drivers(1)
    b = book().json()
    res = client.post(f"/bookings/{b['booking_id']}/complete")
    assert res.status_code == 200 and res.json()["status"] == "completed"
    assert client.get("/nearest", params=RIDER).json()["found"] == 1
    assert book().json()["driver_id"] == "d0"


def test_cancelling_works_the_same_way():
    line_of_drivers(1)
    b = book().json()
    assert client.post(f"/bookings/{b['booking_id']}/cancel").json()["status"] == "cancelled"
    assert store.r.exists(f"{store.KEY}:busy:d0") == 0


def test_finishing_twice_is_a_409():
    line_of_drivers(1)
    b = book().json()
    client.post(f"/bookings/{b['booking_id']}/complete")
    again = client.post(f"/bookings/{b['booking_id']}/cancel")
    assert again.status_code == 409
    assert "already completed" in again.json()["detail"]


def test_unknown_and_malformed_booking_ids():
    assert client.get("/bookings/aaaaaaaaaaaa").status_code == 404
    assert client.post("/bookings/aaaaaaaaaaaa/complete").status_code == 404
    assert client.get("/bookings/not-an-id").status_code == 422


def test_an_old_booking_cannot_free_a_driver_that_now_belongs_to_a_new_booking():
    line_of_drivers(1)
    old = book().json()
    store.r.delete(f"{store.KEY}:busy:d0")            # pretend the busy key expired
    new = book().json()                               # d0 is booked again, by someone else
    assert new["driver_id"] == "d0" and new["booking_id"] != old["booking_id"]
    client.post(f"/bookings/{old['booking_id']}/complete")
    assert store.r.get(f"{store.KEY}:busy:d0") == new["booking_id"]     # still busy for the new booking


# ---------------------------------------------------------------- the important one: races

def test_many_riders_at_once_never_get_the_same_driver():
    line_of_drivers(5)
    with ThreadPoolExecutor(max_workers=20) as pool:
        results = list(pool.map(lambda _: store.book(RIDER["lat"], RIDER["lon"]), range(40)))
    winners = [b for b in results if b is not None]
    assert len(winners) == 5                                           # 5 drivers, 5 bookings
    assert sorted(b["driver_id"] for b in winners) == [f"d{i}" for i in range(5)]
    assert len({b["booking_id"] for b in winners}) == 5
    assert results.count(None) == 35
