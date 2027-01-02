# cab-matcher

**How do ride-hailing apps find the nearest free driver in milliseconds?** This project builds that
system from scratch, one measured step at a time: a brute-force baseline, a grid index, Redis
geo-search, a FastAPI service, load tests, a live React map, race-free bookings, and an LLM agent
that can search and propose bookings.

![Live map: drivers move, the 3 nearest turn green, a booked driver turns amber](docs/demo.gif)

![A booking in progress, with the chat box](docs/booking.png)

## What it does

- **Finds the k nearest free drivers** to a rider among thousands of moving drivers.
- **Books a driver** with no double booking, even when many riders ask at the same instant.
- **Shows it live** on a React + Leaflet map: free, nearest, busy and booked drivers in different colours.
- **Talks to an agent**: "book a cab from Palasia". The agent (Gemini, or a rule-based stand-in)
  only *proposes* the booking. The page asks the person to confirm, and only that click books.

## Architecture

```mermaid
flowchart LR
    UI["React + Leaflet UI<br/>map, booking, chat"]
    API["FastAPI<br/>validation, bookings"]
    R[("Redis<br/>GEO index + busy keys")]
    AG["Agent loop<br/>validated tools,<br/>human confirmation"]
    LLM["Gemini or<br/>rule-based model"]
    SIM["Driver simulator"]

    UI -->|"GET /drivers, /nearest<br/>POST /bookings"| API
    UI -->|"POST /agent/chat"| API
    API --> R
    API --> AG
    AG -->|"tool calls over HTTP"| API
    AG --> LLM
    SIM -->|"GEOADD every second"| R
```

**Stack:** Python, FastAPI, Pydantic, Redis (GEO), React, Vite, Leaflet, Google Gemini API, pytest, Vitest.

## Highlights

| What | Result |
|---|---|
| Nearest driver among 100,000 | Brute force ~776 ms, grid ~10.5 ms, Redis ~4.9 ms (single runs on one laptop) |
| Double booking | A test fires 40 simultaneous bookings at 5 drivers: exactly 5 succeed, all with different drivers |
| Load test | Throughput flattens at about 87 requests/s on one laptop; latency then grows as Little's Law predicts |
| Agent safety | Tool arguments are validated, unknown tools refused, steps capped, bookings need a human click |
| Rate limiting | `/agent/chat` allows 10 requests a minute per client, then HTTP 429; the counter is a Redis key set by one atomic Lua script |
| Tests | 133 backend and 12 frontend tests; the Gemini API is replaced by a fake server in tests |

Timings come from one laptop (Windows, with Redis in WSL) and drifted about 2x between runs, so
only large differences are meaningful. Details are in the build log below.

## Quick start

You need Python 3, Node and Redis 6.2 or newer (on Windows, use WSL for Redis). It was tested with
Python 3.13 and 3.14 on Windows with Redis in WSL. Four terminals:

1. **Redis:** `redis-server`
2. **API:** `pip install -r requirements.txt`, then `cd backend` and `uvicorn api:app --port 8000`
3. **Drivers:** `cd backend` and `python simulate.py 300`
4. **UI:** `cd frontend`, `npm install`, `npm run dev`, then open http://localhost:5173

Click the map, press "Book nearest driver", then "Complete trip". Without a Gemini key the chat
uses the rule-based model, and the model name is shown in the chat title. To use Gemini, see
"Day 11" under **Run it** below.

## Known limits

- The drivers are simulated, and there is no pickup or routing logic.
- The map polls once a second. WebSockets would send only changes.
- `/agent/chat` is rate limited per IP but has no login, so it is for local use only.
- Repeating `POST /bookings` books again; a real service would use an idempotency key.
- The place list for the agent is small (6 places in Indore, coordinates approximate).
- Benchmarks are single-laptop runs, not production numbers.

## Contents

- [Build log](#build-log) (every stage, with measurements)
- [API](#api)
- [Bookings](#bookings-day-10), [Rate limiting](#rate-limiting-day-13) and [Agent](#agent-days-8-and-9)
- [Run it](#run-it) (every stage, step by step)
- [What I learned](#what-i-learned-so-far)
- [Project layout](#project-layout) and [Roadmap](#roadmap)

---

# Build log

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
| 9 | `backend/gemini_model.py`, `list_models.py`, `test_gemini_model.py` | A real LLM (Google Gemini) behind the same loop, with two tools and retries |
| 10 | `backend/store.py`, `api.py`, `test_booking.py`, `test_agent_booking.py` | Bookings: atomic driver claim, busy drivers, agent booking with human confirmation |
| 11 | `frontend/src/` (`ChatBox.jsx`, `Panel.jsx`, `MapView.jsx`, `App.jsx`), `POST /agent/chat` | React UI: book from the map, busy drivers in grey, a chat box where the agent can only propose a booking |
| 12 | `README.md`, `LICENSE`, `.gitignore`, `docs/` | Portfolio polish: recruiter-style README, screenshots, demo GIF, MIT license |
| 13 | `backend/ratelimit.py`, `test_ratelimit.py` | Rate limit on `/agent/chat`: Redis counter with an atomic Lua script, 429 and a friendly message |
| 14 | `backend/eta.py`, `test_eta.py`, `store.py` | ETA-based matching: Redis finds the closest candidates, a travel-time model re-ranks them |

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
| GET | `/drivers?lat=..&lon=..&radius_km=..&limit=..` | Drivers inside a circle, nearest first, each with a `busy` flag (used by the map) |
| GET | `/nearest?lat=..&lon=..&k=5` | The k nearest free drivers (add `&available_only=false` to include busy ones, or `&sort=eta` to rank by estimated arrival time and get `eta_min`) |
| POST | `/bookings` | Book the nearest free driver for a rider (`{"lat":..,"lon":..}`; add `?sort=eta` to book the soonest-arriving one), 404 if nobody is free |
| GET | `/bookings/{booking_id}` | Look up a booking |
| POST | `/bookings/{booking_id}/complete` | Finish the trip and free the driver (409 if already finished) |
| POST | `/bookings/{booking_id}/cancel` | Cancel and free the driver (409 if already finished) |
| POST | `/agent/chat` | Send a sentence (`{"message":".."}`) to the agent. Returns the answer, the model used and a trace. A booking request comes back as `pending_booking` and is never booked here. Limited per client IP: `429` with a "try again in N seconds" message after 10 calls a minute |
| GET | `/map/` | The Day 6 plain-HTML live map |

Interactive docs are served at `/docs` when the server is running.

CORS: the API allows browser pages from `http://localhost:5173` and
`http://127.0.0.1:5173` (the Vite dev server) for GET, POST, PUT and DELETE. Edit
`ALLOWED_ORIGINS` in `backend/api.py` to change it.

## Bookings (Day 10)

A booking gives a rider the nearest free driver and marks that driver busy.

- **No double booking.** The claim is a Redis `SET ... NX`: only one caller can
  create a driver's busy key, so two riders asking at the same instant never get
  the same driver. A test fires 40 simultaneous bookings at 5 drivers and checks
  that exactly 5 succeed with 5 different drivers.
- **Busy drivers are skipped.** `/nearest` fetches extra candidates and filters
  out busy ones (widening the fetch if the closest ones are all busy).
- **No stuck drivers.** The busy key expires by itself after 10 minutes
  (`BUSY_TTL_SECONDS`), so a crash never locks a driver forever.
- **Safe release.** Completing or cancelling frees the driver only if the busy
  key still holds that booking's id (a small Lua compare-and-delete), so an old
  booking can never free a driver that now belongs to a newer one.

Known limits: the simulated drivers keep moving after a booking (there is no
pickup logic), and repeating `POST /bookings` books again (a real service would
use an idempotency key).

## Rate limiting (Day 13)

Every `/agent/chat` call can cost real LLM quota and the route has no login, so
it is limited per client IP: 10 requests per 60 seconds, then HTTP `429` with a
`Retry-After` header and a message saying how long to wait. The page shows that
message in the chat.

- **Fixed window in Redis.** Each caller gets a counter that lives for the
  window. Each request adds 1, and above the limit the request is refused.
- **Atomic.** "Add 1, and set the expiry if the counter is new" is one small Lua
  script, so two simultaneous requests cannot leave a counter that never expires.
  A test sends 40 requests from 20 threads and checks that exactly the allowed
  number get in.
- **Settings.** `CHAT_LIMIT` (default 10) and `CHAT_WINDOW_SECONDS` (default 60).
- Only `/agent/chat` is limited. The code is in `backend/ratelimit.py`.

Known limits: it counts per IP, which is not real authentication (behind a proxy
many people can share one IP, and one person can change IP). A fixed window also
allows a burst at the window edge. A sliding window avoids that at the cost of
more Redis work.

## ETA matching (Day 14)

The closest driver in a straight line is not always the one who arrives first. With `sort=eta`
(the page uses it) matching works in two stages, like real dispatch systems:

1. **Find candidates cheaply.** Redis returns the 25 closest free drivers by straight-line distance.
2. **Re-rank by ETA.** For only those 25, `backend/eta.py` estimates the travel time and the
   list is sorted by it. Booking with `?sort=eta` claims the soonest driver with the same atomic
   `SET NX` as before.

The ETA is a simple model, not a routing engine: road distance is 1.3 x the straight line, and speed
rises from 15 km/h at the city centre to 30 km/h at 5 km out. A test builds a case where a driver
1.0 km away in the slow zone loses to one 1.15 km away in the faster zone. Swapping in a real
router (OSRM, Google Routes) would only replace `eta_minutes`.

Known limits: the speeds are made up, there is no live traffic or one-way streets, and a driver
outside the closest 25 is never considered.

## Agent (Days 8 and 9)

`backend/agent.py` turns a sentence such as "3 nearest cabs to Vijay Nagar" into
calls to the API and answers in words. The loop is the one LLM agents use: the
model decides, our code runs a tool, the result goes back to the model, and the
model gives the final answer.

The model is a swappable part (anything with a `next_step(messages)` method):

- `RuleBasedModel` (Day 8): a plain-Python stand-in that reads place names and
  counts with regular expressions. It is not an LLM and only understands simple
  requests. It is used in most of the tests.
- `GeminiModel` (Day 9, `gemini_model.py`): Google Gemini over its REST API with
  `httpx`. Start the CLI with `--llm` to use it.

Three tools are available to the model:

- `lookup_place(name)`: place name to coordinates, from a small list in
  `places.py` (approximate, a few hundred metres).
- `find_nearest_drivers(lat, lon, k)`: calls `GET /nearest`.
- `book_driver(lat, lon)` (Day 10): calls `POST /bookings`. This one changes
  something in the world, so it only runs after a human confirms: the CLI asks
  `[y/N]` and shows the validated coordinates. With no confirmation function, or
  a "no", nothing is booked and the model is told so. The Gemini side of
  booking is covered by tests with a scripted fake Gemini, and was checked by
  hand once against the real model (`gemini-3.5-flash-lite`): "book me a cab at
  Palasia" asked for confirmation before booking, and "what cabs are near
  Palasia?" only searched. That is one run each, not a guarantee.

With Gemini the model chains them itself: look up the place, then search near
those coordinates, so coordinates come from a tool and not from the model's memory.

Whatever the model produces is treated as untrusted input:

- Tool arguments are validated with Pydantic before anything runs (the agent
  allows 1 to 10 drivers, stricter than the API's 50).
- Unknown tool names are refused, and the number of steps is capped.
- If the API is down or the model fails, the agent says so instead of crashing.

Gemini details:

- Gemini 3 and newer models require the "thought signature" from each function
  call to be sent back with the next request, so the raw model part is stored
  and echoed unchanged. A test fails if this is broken.
- Temporary errors (429, 500, 502, 503, 504, network errors) are retried twice
  with a 1 s and 3 s pause, and a server "retry-after" hint is respected up to
  10 s. Errors on our side (400, 401, 403, 404) are not retried.
- The API key is read from the `GEMINI_API_KEY` environment variable and sent in
  a request header. It is never in the code, the URL or an error message.
- Model names change often, so the model is the `GEMINI_MODEL` setting and
  `python list_models.py` shows which names your key can use.
- On the free tier Google may use prompts to improve its products, so send
  nothing private.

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

Day 11, booking and chat in the page. Same four terminals. To make the chat use
Gemini, set the key in the terminal that starts the API (the model is chosen
when the server starts); without a key the chat uses the rule-based model:

```
read -s GEMINI_API_KEY
export GEMINI_API_KEY
export GEMINI_MODEL=gemini-3.5-flash-lite
uvicorn api:app --reload --port 8000
```

In the page: click the map, press "Book nearest driver" (your driver turns
amber), then "Complete trip". In the chat try `book a cab from Palasia`: it
shows Confirm and No thanks, and only Confirm books. The chat title shows which
model answered. The agent calls the API on `127.0.0.1:8000`; set `CAB_API_URL`
if you run it on another port. `/agent/chat` is rate limited (Day 13) but has no
login, so it is for local use only.

Day 8, the agent (needs Redis, the API and some drivers from the simulator):

```
cd backend
python agent_cli.py "3 nearest cabs to Vijay Nagar"
python agent_cli.py "show 50 nearest drivers to Rajwada"
```

Day 10, booking (needs Redis, the API and some drivers from the simulator):

```
cd backend
python agent_cli.py "book a cab from Vijay Nagar"     # asks [y/N] first
```

Free the driver afterwards at http://127.0.0.1:8000/docs with
`POST /bookings/{booking_id}/complete`, or it frees itself after 10 minutes.

Day 9, a real LLM. Get a free key from Google AI Studio. In the terminal that
will run the agent, type it without echo and without saving it to a file:

```
read -s GEMINI_API_KEY
export GEMINI_API_KEY
cd backend
python list_models.py                       # model names your key can use
export GEMINI_MODEL=gemini-3.5-flash-lite   # optional; pick any name from the list
python agent_cli.py --llm "3 nearest cabs to Vijay Nagar"
```

Tests (none of them need a key; Gemini is replaced by a fake server):

```
cd backend && python -m pytest -q     # 133 tests
cd frontend && npm test               # 12 tests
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
- Treat an LLM like any other untrusted client. Its tool arguments are
  validated, its tool names checked and its steps capped, however good the model is.
- Give the model tools instead of trusting its memory: it looks up coordinates
  and does not invent them.
- External APIs fail temporarily. I hit a 503 "high demand" error on one model
  on day one of using Gemini, so errors like it are retried with a pause and a
  cap, while errors caused by my own request are not.
- Two riders must never get one driver. Let the database arbitrate with an
  atomic claim (`SET NX`), not a read followed by a write, and test it with
  real concurrency. Release a claim only if it is still yours (compare-and-delete).
- An agent that can only look things up is low risk; one that can act is not.
  Actions need a human confirmation, and the checks run on validated arguments.
- A key belongs in an environment variable. It stays out of the code, the URL,
  the logs and git.
- Fake the LLM in tests so every path (blocked, empty, rate-limited, invalid
  arguments) is covered exactly. The real model is checked by hand.
- The agent may propose, only a person may act. The chat endpoint never books:
  it returns a `pending_booking`, and the page's Confirm button makes the real
  `POST /bookings`. A model can be wrong or manipulated, so the click is the gate.
- When the UI refreshes every second, errors from user actions need their own
  state. A shared error message was wiped by the next refresh.
- A CSS class name is global: my legend dot and the driver list both used
  `nearest`, so the list's margins pushed the dot out of line. Scope styles
  (`pre.nearest`) or use distinct names.
- Protect the expensive endpoint. A counter per caller in Redis, created and
  given its expiry in one Lua script, stops one client from burning LLM quota.
  Tell the client how long to wait (429 and a message) instead of just failing.
- Split the problem in two. A cheap index finds a small set of candidates, and an
  expensive model ranks only those. The ranking can change without touching the
  index, and a straight-line "nearest" is not always the soonest to arrive.
- CORS is enforced by the browser, not the server. A page on one origin can
  only read an API on another if the API names that origin, so the API uses an
  allowlist instead of `*`.

## Project layout

```
day1_bruteforce.py   day2_grid.py   day3_redis.py     early experiments (Days 1 to 3) and their tests
backend/
  api.py             FastAPI app: drivers, nearest, bookings, agent chat
  ratelimit.py       per-client rate limit (Redis counter + Lua script)
  store.py           all Redis access: geo index, busy keys, bookings
  agent.py           the agent loop, tools, validation, rule-based model
  gemini_model.py    Gemini behind the same interface, with retries
  simulate.py        moving drivers      seed.py, loadtest.py, measure.py: data and benchmarks
  test_*.py          backend tests
frontend/src/        React app: App, MapView, Panel, ChatBox, api.js
```

## Roadmap

- Next: a deployed demo (so the repo can be tried without installing anything)
- Later: WebSockets instead of polling, real authentication, and a real routing engine for ETAs