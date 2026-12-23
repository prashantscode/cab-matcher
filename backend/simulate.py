import math
import random
import sys
import time

import store

CENTER_LAT, CENTER_LON = 22.7196, 75.8577
AREA = 0.04            # drivers roam inside about +-4.4 km of the center
SPEED_MPS = 8.0        # about 29 km/h
SPEEDUP = 10           # demo time runs 10x faster than real life so motion is visible; use 1 for realism
TICK = 1.0             # seconds between position updates
M_PER_DEG = 111_320.0  # meters per degree of latitude


def make_fleet(n):
    return [
        {
            "id": f"sim{i}",
            "lat": CENTER_LAT + random.uniform(-AREA, AREA),
            "lon": CENTER_LON + random.uniform(-AREA, AREA),
            "heading": random.uniform(0, 2 * math.pi),    # 0 = north, pi/2 = east
        }
        for i in range(n)
    ]


def step(fleet):
    """Move every driver a little along its heading. Returns GEOADD arguments."""
    dist = SPEED_MPS * SPEEDUP * TICK                       # meters this tick
    values = []
    for d in fleet:
        d["heading"] += random.uniform(-0.3, 0.3)           # gentle steering
        d["lat"] += dist * math.cos(d["heading"]) / M_PER_DEG
        d["lon"] += dist * math.sin(d["heading"]) / (M_PER_DEG * math.cos(math.radians(d["lat"])))
        if abs(d["lat"] - CENTER_LAT) > AREA or abs(d["lon"] - CENTER_LON) > AREA:
            d["heading"] += math.pi                         # turn around at the edge
            d["lat"] = min(max(d["lat"], CENTER_LAT - AREA), CENTER_LAT + AREA)
            d["lon"] = min(max(d["lon"], CENTER_LON - AREA), CENTER_LON + AREA)
        values.extend((d["lon"], d["lat"], d["id"]))        # longitude first
    return values


def main(n):
    fleet = make_fleet(n)
    print(f"Simulating {n} drivers, updating once per second. Press Ctrl+C to stop.")
    try:
        while True:
            started = time.perf_counter()
            store.r.geoadd(store.KEY, step(fleet))          # one round trip for the whole fleet
            time.sleep(max(0.0, TICK - (time.perf_counter() - started)))
    except KeyboardInterrupt:
        store.r.zrem(store.KEY, *[d["id"] for d in fleet])
        print("Stopped. Simulated drivers removed.")


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 200)