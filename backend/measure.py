import statistics
import time

import httpx

URL = "http://127.0.0.1:8000/nearest"
PARAMS = {"lat": 22.7196, "lon": 75.8577, "k": 3}

server_ms, total_ms = [], []
with httpx.Client() as client:
    client.get(URL, params=PARAMS)  # warm-up request, not counted
    for _ in range(50):
        t = time.perf_counter()
        res = client.get(URL, params=PARAMS)
        total_ms.append((time.perf_counter() - t) * 1000)
        server_ms.append(float(res.headers["x-process-time-ms"]))


def summary(name, xs):
    p95 = statistics.quantiles(xs, n=20)[-1]
    print(f"{name}: median {statistics.median(xs):.1f} ms | p95 {p95:.1f} ms | "
          f"min {min(xs):.1f} | max {max(xs):.1f}")


summary("server-side (X-Process-Time)", server_ms)
summary("full round trip (client)    ", total_ms)