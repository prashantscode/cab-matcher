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
| 6 | `backend/static/index.html`, `backend/simulate.py` | Live Leaflet map with moving simulated drivers and click-to-match |
| 7 | `frontend/`, CORS in `backend/api.py` | React + Vite + react-leaflet frontend that polls the API; CORS allowlist |
| 8 | `backend/agent.py`, `places.py`, `agent_cli.py`, `test_agent.py` | Agent loop that turns a sentence into a validated API call (rule-based stand-in model) |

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

### Live map

About 300 simulated drivers; the page refreshes once a second. One refresh
(API call, parsing, and moving ~300 dots) showed about 83-85 ms in my browser
on Day 6 and about 184 ms on Day 7 with the React app, the API, Redis and the
simulator all running on one laptop. These are demo readings, not API
benchmarks, and the two are not a fair comparison.

## API

| Method | Path | What it does |
|---|---|---|
| GET | `/health` | Is the service and Redis alive? |
| PUT | `/drivers/{driver_id}/location` | Create or move a driver |
| GET | `/drivers/{driver_id}` | Where is this driver? |
| DELETE | `/drivers/{driver_id}` | Driver goes offline |
| GET | `/drivers?lat=..&lon=..&radius_km=..&limit=..` | Drivers inside a circle, nearest first (used by the map) |
| GET | `/nearest?lat=..&lon=..&k=5` | The k nearest drivers to a rider |
| GET | `/map/` | The Day 6 plain-HTML live map |

Interactive docs are served at `/docs` when the server is running.

CORS: the API allows browser pages from `http://localhost:5173` and
`http://127.0.0.1:5173` (the Vite dev server) for GET, PUT and DELETE. Edit
`ALLOWED_ORIGINS` in `backend/api.py` to change it.

## Agent (Day 8)

`backend/agent.py` turns a sentence such as "3 nearest cabs to Vijay Nagar" into a
call to `GET /nearest` and answers in words. The loop is the one LLM agents use:
the model decides, our code runs the tool, the result goes back to the model, and
the model gives the final answer.

The model is a swappable part. Today it is `RuleBasedModel`, a plain-Python
stand-in that reads place names and counts with regular expressions. It is not
an LLM and only understands simple requests. A real LLM is planned for Day 9.

Whatever the model produces is treated as untrusted input:

- Tool arguments are validated with Pydantic before the API is called (the agent
  allows 1 to 10 drivers, stricter than the API's 50).
- Unknown tool names are refused, and the number of steps is capped.
- If the API is down or returns an error, the agent says so instead of crashing.

Place coordinates in `places.py` are approximate (a few hundred metres).

```
python agent_cli.py "3 nearest cabs to Vijay Nagar"
```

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

Day 6, the live map. Clear old data first, then run the server and the simulator
in two terminals:

```
redis-cli del drivers
cd backend
python -m uvicorn api:app --reload
python simulate.py 300
```

Then open http://127.0.0.1:8000/map/ and click the map to place a rider. Stop
the simulator with Ctrl+C and it removes its own drivers.

Day 7, the React frontend. Run Redis, the API and the simulator as above, then
in a fourth terminal:

```
cd frontend
npm install
npm run dev
```

Open http://localhost:5173 and click the map to place a rider (drag the pin to
move it). The 3 nearest drivers turn green and are listed in the panel.

Day 8, the agent (needs Redis, the API and some drivers from the simulator):

```
cd backend
python agent_cli.py "3 nearest cabs to Vijay Nagar"
python agent_cli.py "show 50 nearest drivers to Rajwada"
```

Tests:

```
cd backend && python -m pytest -q     # 52 tests
cd frontend && npm test               # 4 tests
```

Windows note: if `npm run dev` fails with an "Application Control policy has
blocked this file" error for `rolldown-binding...node`, install the WebAssembly
fallback, using the same version that `npm ls rolldown` shows:

```
npm install -D @rolldown/binding-wasm32-wasi@<version> --force
```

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
- Never send everything to the browser. The map asks for a circle around the
  screen and gets at most 500 drivers, so response size stays bounded.
- Polling is simple but costs requests even when nothing changed: each open map
  makes 2 requests per second.
- In React, state lives in one parent (`App`) and children display it through
  props. A `useEffect` that starts a polling loop must clean it up, and a
  stable `key` on each marker lets React move dots instead of rebuilding them.
- An agent is a loop: the model decides, our code runs a tool, the result goes
  back, repeat. The model's output is untrusted, so arguments are validated
  before any API call, unknown tools are refused and the loop is capped.
- Test agents with a fake model: the loop, the validation and the error paths
  can be tested exactly, without paying for or trusting a real LLM.
- CORS is enforced by the browser, not the server. A page on one origin can
  only read an API on another if the API names that origin, so the API uses an
  allowlist instead of `*`.

## Roadmap

- Day 9: replace the stand-in model with a real LLM (same loop, same validation)
- Later: actually book a driver (assign it so it stops showing as free), then
  ETA-based matching