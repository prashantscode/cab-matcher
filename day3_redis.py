import random
import time

import redis

from day1_bruteforce import make_drivers, nearest_drivers, CENTER_LAT, CENTER_LON
from day2_grid import build_grid, nearest_drivers_grid, random_rider, bench

r = redis.Redis(host="localhost", port=6379, decode_responses=True)
KEY = "drivers"


def load_drivers(drivers, chunk=5000):
    """Bulk-load drivers. GEOADD takes (lon, lat, member) triples."""
    r.delete(KEY)
    pipe = r.pipeline()                      # batch commands into fewer round trips
    for i in range(0, len(drivers), chunk):
        values = []
        for d in drivers[i:i + chunk]:
            values.extend((d["lon"], d["lat"], d["id"]))   # longitude FIRST
        pipe.geoadd(KEY, values)
    pipe.execute()


def move_driver(driver_id, lat, lon):
    """Re-running GEOADD on an existing member updates its position."""
    r.geoadd(KEY, (lon, lat, driver_id))


def nearest_drivers_redis(lat, lon, k=5, start_radius_km=1.0, max_radius_km=100.0):
    """Search a circle, doubling the radius until it contains k drivers."""
    radius = start_radius_km
    res = []
    while radius <= max_radius_km:
        res = r.geosearch(
            KEY, longitude=lon, latitude=lat,
            radius=radius, unit="km",
            sort="ASC", count=k, withdist=True,
        )
        if len(res) == k:
            break
        radius *= 2
    return [(float(dist), int(member)) for member, dist in res]


if __name__ == "__main__":
    random.seed(42)
    r.ping()
    for n in (1_000, 10_000, 100_000):
        drivers = make_drivers(n)
        grid = build_grid(drivers)

        t = time.perf_counter()
        load_drivers(drivers)
        load_ms = (time.perf_counter() - t) * 1000

        riders = [random_rider() for _ in range(200)]
        brute_ms = bench(lambda a, b: nearest_drivers(drivers, a, b), riders[:5])
        grid_ms = bench(lambda a, b: nearest_drivers_grid(grid, a, b), riders)
        redis_ms = bench(lambda a, b: nearest_drivers_redis(a, b), riders)

        print(f"{n:>7} drivers | load: {load_ms:7.1f} ms | brute: {brute_ms:8.1f} ms | "
              f"grid: {grid_ms:6.3f} ms | redis: {redis_ms:6.3f} ms")