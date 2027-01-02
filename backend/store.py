import os
import time
import uuid

import redis

import eta

REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
KEY = os.environ.get("DRIVERS_KEY", "drivers")
MAX_RADIUS_KM = 100.0
BUSY_TTL_SECONDS = int(os.environ.get("BUSY_TTL_SECONDS", "600"))   # a booked driver frees itself after this
BOOKING_TTL_SECONDS = 24 * 3600                                    # booking records are kept one day

# One client = one connection pool, safe to share across threads.
r = redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)


def ping() -> bool:
    try:
        return bool(r.ping())
    except redis.exceptions.RedisError:
        return False


def set_location(driver_id: str, lat: float, lon: float) -> None:
    r.geoadd(KEY, (lon, lat, driver_id))          # longitude first


def get_location(driver_id: str):
    pos = r.geopos(KEY, driver_id)[0]             # None if the driver is unknown
    if pos is None:
        return None
    lon, lat = pos
    return lat, lon


def remove_driver(driver_id: str) -> bool:
    return r.zrem(KEY, driver_id) == 1


def nearest(lat, lon, k, start_radius_km=1.0, max_radius_km=MAX_RADIUS_KM):
    """k nearest drivers as (driver_id, distance_km), closest first."""
    radius = start_radius_km
    while True:
        radius = min(radius, max_radius_km)
        res = r.geosearch(
            KEY, longitude=lon, latitude=lat,
            radius=radius, unit="km",
            sort="ASC", count=k, withdist=True,
        )
        if len(res) == k or radius >= max_radius_km:
            return [(member, float(dist)) for member, dist in res]
        radius *= 2


def within_radius(lat, lon, radius_km, limit):
    """Drivers inside a circle, nearest first, as (driver_id, lat, lon). Used by the map."""
    res = r.geosearch(
        KEY, longitude=lon, latitude=lat,
        radius=radius_km, unit="km",
        sort="ASC", count=limit, withcoord=True,
    )
    # With WITHCOORD, redis-py gives [member, (lon, lat)] for each driver.
    return [(member, coord[1], coord[0]) for member, coord in res]


# ---------------------------------------------------------------- bookings (Day 10)
#
# Redis keys (all start with KEY so tests using a separate key never touch real data):
#   <KEY>:busy:<driver_id>   = booking_id   (expires by itself; its existence means "busy")
#   <KEY>:booking:<id>       = hash with the booking's details

# Delete the busy key only if it still holds OUR booking id (compare-and-delete, atomic in Redis).
_RELEASE = """
if redis.call('get', KEYS[1]) == ARGV[1] then
    return redis.call('del', KEYS[1])
end
return 0
"""


def _busy_key(driver_id):
    return f"{KEY}:busy:{driver_id}"


def _booking_key(booking_id):
    return f"{KEY}:booking:{booking_id}"


def busy_among(driver_ids):
    """The subset of driver_ids that currently have a booking."""
    ids = list(driver_ids)
    if not ids:
        return set()
    pipe = r.pipeline(transaction=False)
    for d in ids:
        pipe.exists(_busy_key(d))
    return {d for d, flag in zip(ids, pipe.execute()) if flag}


def nearest_available(lat, lon, k, max_fetch=2000):
    """Like nearest(), but skips drivers who are busy. Fetches extra candidates, then filters."""
    fetch = k * 3 + 10
    while True:
        candidates = nearest(lat, lon, fetch)
        busy = busy_among(m for m, _ in candidates)
        free = [(m, d) for m, d in candidates if m not in busy]
        if len(free) >= k or len(candidates) < fetch or fetch >= max_fetch:
            return free[:k]
        fetch = min(fetch * 2, max_fetch)


def nearest_by_eta(lat, lon, k, available_only=True, candidates=25):
    """The k drivers who can reach the rider soonest: [(driver_id, distance_km, eta_min)].

    Two stages, like real dispatch systems: (1) Redis cheaply finds the `candidates` closest drivers by
    straight-line distance, (2) we compute an ETA for only those and sort by it. So the ETA model
    never has to look at every driver. A driver outside the closest `candidates` is never considered.
    """
    close = nearest_available(lat, lon, candidates) if available_only else nearest(lat, lon, candidates)
    if not close:
        return []
    positions = r.geopos(KEY, *[m for m, _ in close])
    scored = []
    for (driver_id, dist), pos in zip(close, positions):
        if pos is None:                        # the driver went offline a moment ago
            continue
        d_lon, d_lat = pos
        scored.append((driver_id, dist, eta.eta_minutes(d_lat, d_lon, lat, lon)))
    scored.sort(key=lambda t: t[2])
    return scored[:k]


def book(lat, lon, candidates=20, sort="distance"):
    """Give the rider the nearest (or soonest-arriving) free driver, or return None if nobody is free.

    The claim is SET ... NX: Redis lets exactly one caller create the busy key, so two riders
    can never get the same driver, even if they ask at the same instant.
    """
    if sort == "eta":
        options = nearest_by_eta(lat, lon, candidates)
    else:
        options = [(m, d, None) for m, d in nearest_available(lat, lon, candidates)]
    for driver_id, dist, eta_min in options:
        booking_id = uuid.uuid4().hex[:12]
        if r.set(_busy_key(driver_id), booking_id, nx=True, ex=BUSY_TTL_SECONDS):
            booking = {
                "booking_id": booking_id, "driver_id": driver_id, "status": "assigned",
                "rider_lat": lat, "rider_lon": lon,
                "distance_km": round(dist, 3), "created_at": time.time(),
            }
            if eta_min is not None:
                booking["eta_min"] = round(eta_min, 1)
            r.hset(_booking_key(booking_id), mapping=booking)
            r.expire(_booking_key(booking_id), BOOKING_TTL_SECONDS)
            return booking
        # Somebody else claimed this driver a moment ago: try the next one.
    return None


def get_booking(booking_id):
    data = r.hgetall(_booking_key(booking_id))
    if not data:
        return None
    return {
        "booking_id": data["booking_id"], "driver_id": data["driver_id"], "status": data["status"],
        "rider_lat": float(data["rider_lat"]), "rider_lon": float(data["rider_lon"]),
        "distance_km": float(data["distance_km"]), "created_at": float(data["created_at"]),
        "eta_min": float(data["eta_min"]) if "eta_min" in data else None,
    }


def finish_booking(booking_id, new_status):
    """Mark a booking completed or cancelled and free its driver.

    Returns (booking, changed). changed is False if the booking was already finished.
    Returns (None, False) if the booking does not exist.
    """
    booking = get_booking(booking_id)
    if booking is None:
        return None, False
    if booking["status"] != "assigned":
        return booking, False
    r.eval(_RELEASE, 1, _busy_key(booking["driver_id"]), booking_id)
    r.hset(_booking_key(booking_id), "status", new_status)
    booking["status"] = new_status
    return booking, True