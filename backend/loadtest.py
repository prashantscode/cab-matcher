import math
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

BASE = "http://127.0.0.1:8000"
CENTER_LAT, CENTER_LON = 22.7196, 75.8577
SPREAD = 0.15
STEP = 0.0005   # about 55 m per move


def percentile(sorted_values, p):
    """Nearest-rank percentile: line the times up, then pick the one p% of the way down."""
    rank = math.ceil(p / 100 * len(sorted_values))      # 1-based position in the line
    return sorted_values[max(rank, 1) - 1]


def search_worker(stop_at):
    """One fake rider-app: search again and again until time is up."""
    latencies, errors, count = [], 0, 0
    with httpx.Client(base_url=BASE, timeout=10) as client:
        while time.perf_counter() < stop_at:
            params = {
                "lat": CENTER_LAT + random.uniform(-0.1, 0.1),
                "lon": CENTER_LON + random.uniform(-0.1, 0.1),
                "k": 5,
            }
            start = time.perf_counter()
            try:
                ok = client.get("/nearest", params=params).status_code == 200
            except httpx.HTTPError:
                ok = False
            ms = (time.perf_counter() - start) * 1000
            count += 1
            if not ok:
                errors += 1
            elif count > 1:              # the first request opens the connection, so skip it
                latencies.append(ms)
    return latencies, errors


def update_worker(driver_ids, stop_at):
    """One fake fleet: moves its drivers in small random steps and reports each move."""
    pos = {d: [CENTER_LAT + random.uniform(-SPREAD, SPREAD),
               CENTER_LON + random.uniform(-SPREAD, SPREAD)] for d in driver_ids}
    latencies, errors, count = [], 0, 0
    with httpx.Client(base_url=BASE, timeout=10) as client:
        while time.perf_counter() < stop_at:
            for d in driver_ids:
                if time.perf_counter() >= stop_at:
                    break
                p = pos[d]
                p[0] += random.uniform(-STEP, STEP)
                p[1] += random.uniform(-STEP, STEP)
                start = time.perf_counter()
                try:
                    ok = client.put(f"/drivers/{d}/location",
                                    json={"lat": p[0], "lon": p[1]}).status_code == 200
                except httpx.HTTPError:
                    ok = False
                ms = (time.perf_counter() - start) * 1000
                count += 1
                if not ok:
                    errors += 1
                elif count > 1:
                    latencies.append(ms)
    return latencies, errors


def merge(results):
    return [x for lats, _ in results for x in lats], sum(e for _, e in results)


def run(searchers, updaters, seconds, drivers_per_updater=100):
    stop_at = time.perf_counter() + seconds
    with ThreadPoolExecutor(max_workers=searchers + updaters) as pool:
        s_futs = [pool.submit(search_worker, stop_at) for _ in range(searchers)]
        u_futs = [
            pool.submit(update_worker, [f"sim{u}_{i}" for i in range(drivers_per_updater)], stop_at)
            for u in range(updaters)
        ]
        return merge([f.result() for f in s_futs]), merge([f.result() for f in u_futs])


def report(label, workers, latencies, errors, seconds):
    if not latencies:
        print(f"{label:<7} {workers:>3} workers | no successful requests, errors={errors}")
        return
    s = sorted(latencies)
    mean = sum(s) / len(s)
    rps = len(s) / seconds
    in_flight = rps * mean / 1000                # Little's Law: L = arrival rate x time inside
    print(f"{label:<7} {workers:>3} workers | {rps:7.1f} req/s | mean {mean:6.1f} ms | "
          f"p50 {percentile(s, 50):6.1f} | p95 {percentile(s, 95):6.1f} | "
          f"p99 {percentile(s, 99):6.1f} | max {s[-1]:6.1f} | in flight {in_flight:5.1f} | errors {errors}")


def check_server():
    try:
        httpx.get(f"{BASE}/health", timeout=5).raise_for_status()
    except httpx.HTTPError as e:
        sys.exit(f"Server not reachable at {BASE}: {e}")


if __name__ == "__main__":
    check_server()

    # Quick mode: python loadtest.py WORKERS [SECONDS]  -> one search-only phase
    if len(sys.argv) > 1:
        workers = int(sys.argv[1])
        seconds = int(sys.argv[2]) if len(sys.argv) > 2 else 10
        (s_lat, s_err), _ = run(workers, 0, seconds)
        report("search", workers, s_lat, s_err, seconds)
        sys.exit(0)

    seconds = 10
    print(f"Each phase runs {seconds} s. Searches only, with more and more workers:")
    for n in (1, 2, 5, 10, 20, 50):
        (s_lat, s_err), _ = run(n, 0, seconds)
        report("search", n, s_lat, s_err, seconds)

    print("\nMixed: 10 searchers + 5 updaters (500 drivers moving):")
    (s_lat, s_err), (u_lat, u_err) = run(10, 5, seconds)
    report("search", 10, s_lat, s_err, seconds)
    report("update", 5, u_lat, u_err, seconds)