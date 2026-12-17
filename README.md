# cab-matcher

Building a nearest-driver matching system from scratch, one step at a time.
Each stage is benchmarked against the previous one and checked for correctness
against the brute-force baseline.

## Stages

| Day | File | Idea |
|---|---|---|
| 1 | `day1_bruteforce.py` | Haversine distance, scan every driver |
| 2 | `day2_grid.py` | Grid index with exact ring-search stopping rule |
| 3 | `day3_redis.py` | Redis GEOSEARCH (geohash in a sorted set) |

## Results (100,000 drivers, one laptop, single runs)

| Method | Time per search |
|---|---|
| Brute force | ~776 ms |
| Grid | ~10.5 ms |
| Redis | ~4.9 ms |

Numbers vary between runs and machines. Redis per-call overhead dominates at
small sizes (an empty PING costs ~2.6 ms in my setup).

## Run it

pip install -r requirements.txt
python day1_bruteforce.py
python day2_grid.py
python test_day2.py

Day 3 needs a Redis server (6.2+) running on localhost:6379.