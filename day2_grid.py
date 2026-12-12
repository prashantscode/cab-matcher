import math
import heapq
import time
import random
from collections import defaultdict

from day1_bruteforce import (
    haversine_km, make_drivers, nearest_drivers, CENTER_LAT, CENTER_LON,
)

CELL_SIZE_DEG = 0.01   # about 1.11 km north-south
KM_PER_DEG = 111.19    # km per degree of latitude


def cell_of(lat, lon):
    """Which grid cell contains this point? Returns (row, col)."""
    return (math.floor(lat / CELL_SIZE_DEG), math.floor(lon / CELL_SIZE_DEG))


def build_grid(drivers):
    """Index: dictionary mapping cell -> list of drivers in that cell."""
    grid = defaultdict(list)
    for d in drivers:
        grid[cell_of(d["lat"], d["lon"])].append(d)
    return grid


def ring_cells(r0, c0, ring):
    """Yield only the cells on the square ring at distance `ring`."""
    if ring == 0:
        yield (r0, c0)
        return
    for dc in range(-ring, ring + 1):        # top and bottom rows
        yield (r0 - ring, c0 + dc)
        yield (r0 + ring, c0 + dc)
    for dr in range(-ring + 1, ring):        # left and right columns (corners already done)
        yield (r0 + dr, c0 - ring)
        yield (r0 + dr, c0 + ring)


def _top_k(candidates, lat, lon, k):
    return heapq.nsmallest(
        k,
        ((haversine_km(lat, lon, d["lat"], d["lon"]), d["id"]) for d in candidates),
    )


def nearest_drivers_grid_approx(grid, rider_lat, rider_lon, k=5):
    """FLAWED on purpose: stops after ring 1 once it has k candidates."""
    r0, c0 = cell_of(rider_lat, rider_lon)
    candidates = []
    for ring in range(31):
        for cell in ring_cells(r0, c0, ring):
            candidates.extend(grid.get(cell, []))
        if len(candidates) >= k and ring >= 1:
            break
    return _top_k(candidates, rider_lat, rider_lon, k)


def nearest_drivers_grid(grid, rider_lat, rider_lon, k=5, max_ring=60):
    """Exact version: stops only when no unsearched cell can hold a closer driver."""
    r0, c0 = cell_of(rider_lat, rider_lon)
    # side of the narrowest cell in km (longitude cells shrink with cos(latitude))
    cell_km = CELL_SIZE_DEG * KM_PER_DEG * min(1.0, math.cos(math.radians(rider_lat)))
    best = []
    for ring in range(max_ring + 1):
        for cell in ring_cells(r0, c0, ring):
            for d in grid.get(cell, ()):
                best.append((haversine_km(rider_lat, rider_lon, d["lat"], d["lon"]), d["id"]))
        best = heapq.nsmallest(k, best)
        # Everything not yet searched is at least `ring * cell_km` away.
        if len(best) == k and best[-1][0] <= ring * cell_km:
            break
    return best


def random_rider():
    return (CENTER_LAT + random.uniform(-0.1, 0.1),
            CENTER_LON + random.uniform(-0.1, 0.1))


def bench(fn, riders):
    """Average milliseconds per query over many riders."""
    t = time.perf_counter()
    for lat, lon in riders:
        fn(lat, lon)
    return (time.perf_counter() - t) * 1000 / len(riders)


if __name__ == "__main__":
    random.seed(42)
    for n in (1_000, 10_000, 100_000):
        drivers = make_drivers(n)

        t = time.perf_counter()
        grid = build_grid(drivers)
        build_ms = (time.perf_counter() - t) * 1000

        riders = [random_rider() for _ in range(200)]
        brute_ms = bench(lambda a, b: nearest_drivers(drivers, a, b), riders[:5])
        grid_ms = bench(lambda a, b: nearest_drivers_grid(grid, a, b), riders)

        print(f"{n:>7} drivers | build: {build_ms:7.1f} ms | brute: {brute_ms:8.1f} ms | "
              f"grid: {grid_ms:6.3f} ms | speedup: {brute_ms / grid_ms:6.0f}x | "
              f"non-empty cells: {len(grid)}")