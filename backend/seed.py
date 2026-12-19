import random
import sys

import store

CENTER_LAT, CENTER_LON = 22.7196, 75.8577


def seed(n, spread=0.15, chunk=5000):
    store.r.delete(store.KEY)
    pipe = store.r.pipeline()
    for start in range(0, n, chunk):
        values = []
        for i in range(start, min(start + chunk, n)):
            values.extend((
                CENTER_LON + random.uniform(-spread, spread),
                CENTER_LAT + random.uniform(-spread, spread),
                f"d{i}",
            ))
        pipe.geoadd(store.KEY, values)
    pipe.execute()


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 10_000
    seed(n)
    print(f"Seeded {n} drivers into '{store.KEY}' (ZCARD = {store.r.zcard(store.KEY)})")