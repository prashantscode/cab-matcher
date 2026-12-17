import random
import time

import redis

from day1_bruteforce import make_drivers
from day2_grid import random_rider
from day3_redis import load_drivers, KEY

r = redis.Redis(host="localhost", port=6379, decode_responses=True)


def timed(fn, reps=300):
    fn()  # warm up
    t = time.perf_counter()
    for _ in range(reps):
        fn()
    return (time.perf_counter() - t) * 1000 / reps


def search(lat, lon, radius):
    return r.geosearch(KEY, longitude=lon, latitude=lat, radius=radius, unit="km",
                       sort="ASC", count=5, withdist=True)


print(f"PING: {timed(r.ping):.3f} ms per call")

for n in (1_000, 100_000):
    random.seed(1)
    load_drivers(make_drivers(n))
    lat, lon = random_rider()
    one_call = timed(lambda: search(lat, lon, 1))

    calls = []
    for _ in range(200):
        lat, lon = random_rider()
        radius, c = 1.0, 0
        while radius <= 100:
            c += 1
            if len(search(lat, lon, radius)) == 5:
                break
            radius *= 2
        calls.append(c)

    print(f"{n:>7} drivers: one GEOSEARCH (1 km) = {one_call:.3f} ms | "
          f"avg calls per query = {sum(calls) / len(calls):.2f}")