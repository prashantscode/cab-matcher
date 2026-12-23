import os

import redis

REDIS_HOST = os.environ.get("REDIS_HOST", "localhost")
REDIS_PORT = int(os.environ.get("REDIS_PORT", "6379"))
KEY = os.environ.get("DRIVERS_KEY", "drivers")
MAX_RADIUS_KM = 100.0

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