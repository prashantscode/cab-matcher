# cab-matcher

Building a nearest-driver matching system from scratch, one step at a time.
Each stage is benchmarked against the previous one and checked for correctness
against the brute-force baseline.

## Stages

| Day | Files | Idea |
|---|---|---|
| 1 | `day1_bruteforce.py` | Haversine distance, scan every driver |
| 2 | `day2_grid.py`, `test_day2.py` | Grid index with an exact ring-search stopping rule |
| 3 | `day3_redis.py`, `test_day3.py`, `profile_redis.py`, `latency_check.py` | Redis GEOSEARCH (geohash in a sorted set) and latency profiling |
| 4 | `backend/` | FastAPI backend with validation, tests and latency measurement |
| 5 | `backend/loadtest.py` | Load test: throughput and p50/p95/p99 vs. concurrency, Little's Law check |

## Results

### Search methods (100,000 drivers, one laptop, single runs, Python and Redis both inside WSL)

| Method | Time per search |
|---|---|
| Brute force | ~776 ms |
| Grid | ~10.5 ms |
| Redis | ~4.9 ms |

Numbers vary between runs and machines. With fixed 1 km cells the grid's speedup
caps near 107x (961 cells / 9 searched). At 1,000 drivers my in-process grid
beat Redis, because every Redis call pays a round trip (an empty PING costs
~2.6 ms in my setup).

### API latency (`GET /nearest`, 10,000 drivers, 50 requests, single runs)

| Setup | Server-side median | Round-trip median |
|---|---|---|
| FastAPI on Windows, Redis in WSL | 17.7 ms | 31.7 ms |
| FastAPI inside WSL, next to Redis | 12.8 ms | 26.2 ms |

Server-side time is the `X-Process-Time-ms` response header. Round trip is
measured by the client in `backend/measure.py`. These are single runs, and
later runs on the same laptop drifted by about 2x (see the load test below), so
the gap between the two rows is not conclusive.

### Load test (`GET /nearest`, 10,000 drivers, everything on one laptop, 10 s per step)

| Workers | Req/s | p50 (ms) | p95 (ms) |
|---|---|---|---|
| 1 | 50.2 | 18.7 | 25.6 |
| 2 | 80.7 | 23.8 | 29.1 |
| 5 | 87.1 | 55.9 | 73.5 |
| 10 | 84.8 | 113.7 | 141.3 |
| 20 | 89.3 | 212.7 | 238.7 |
| 50 | 87.1 | 510.2 | 557.0 |

Throughput flattens at about 5 workers, and after that latency grows roughly in
line with Little's Law (workers / throughput): at 10 workers 118 ms predicted
vs 114 ms measured, at 50 workers 574 ms predicted vs ~500 ms measured.

A later run on the same laptop was about half as fast (1 worker: 50 -> 25
req/s) with no code change, so absolute numbers drift ~2x and only large
effects are trustworthy. The client, API and Redis all share one machine.

## API

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Is the service and Redis alive? |
| PUT | `/drivers/{driver_id}/location` | Create or move a driver |
| GET | `/drivers/{driver_id}` | Where is this driver? |
| DELETE | `/drivers/{driver_id}` | Driver goes offline |
| GET | `/nearest?lat=..&lon=..&k=5` | The k nearest drivers to a rider |

Interactive docs are served at `/docs` when the server is running.

## Run it

Install dependencies:

```
pip install -r requirements.txt
```

Days 1 and 2 (no Redis needed):

```
python day1_bruteforce.py
python day2_grid.py
python test_day2.py
```

Day 3 needs a Redis server (6.2 or newer) on `localhost:6379`:

```
python day3_redis.py
python test_day3.py
```

Day 4, the backend (also needs Redis running):

```
cd backend
python seed.py 10000
python -m uvicorn api:app --reload
python -m pytest -v
```

Then open http://127.0.0.1:8000/docs and try `GET /nearest`.

Day 5, the load test (start the server in one terminal, run the test in another):

```
cd backend
python seed.py 10000
python -m uvicorn api:app --no-access-log
python loadtest.py
```

It takes about 80 seconds. For fair numbers, close other apps and plug in the
laptop.

## What I learned so far

- A fast answer is only useful if it is correct, so every stage is compared
  against the brute-force baseline. My first grid version stopped searching too
  early and returned wrong answers until I fixed the stopping rule.
- Fixed-size cells still scale linearly with driver count. Hierarchical indexes
  (geohash, H3) exist to fix that.
- A fast algorithm is not a fast system: network round trips can dominate.
- Validate at the edge. Redis cannot store latitudes beyond 85.05 degrees, so
  the API rejects them with a clear 422.
- Percentiles beat averages: the slowest requests are what users remember.
- Little's Law (requests in flight = arrival rate x time each takes) predicted
  my measured latencies closely once throughput had flattened.
- Benchmarks on a laptop drift. Repeat runs, report ranges, and only trust
  differences larger than the noise.

## Roadmap

- Day 6: a Leaflet map showing live, moving drivers
- Day 7: the same page rebuilt in React
- ETA-based matching and an LLM booking agent