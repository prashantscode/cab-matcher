import time
import redis

for host in ("127.0.0.1", "localhost"):
    r = redis.Redis(host=host, port=6379)
    r.ping()  # open the connection first
    t = time.perf_counter()
    for _ in range(1000):
        r.ping()
    # 1000 pings: total seconds equals milliseconds per ping
    ms_per_ping = time.perf_counter() - t
    print(f"{host:>10}: {ms_per_ping:.3f} ms per ping")