from day1_bruteforce import make_drivers, nearest_drivers, CENTER_LAT, CENTER_LON
from day2_grid import random_rider
from day3_redis import load_drivers, nearest_drivers_redis, move_driver, r, KEY


def test_matches_bruteforce(n, trials=100):
    drivers = make_drivers(n)
    load_drivers(drivers)
    wrong = 0
    for _ in range(trials):
        lat, lon = random_rider()
        truth = [i for _, i in nearest_drivers(drivers, lat, lon)]
        got = [i for _, i in nearest_drivers_redis(lat, lon)]
        if got != truth:
            wrong += 1
    print(f"{n:>6} drivers: redis wrong {wrong}/{trials}")


def test_move():
    before = r.zcard(KEY)
    move_driver(0, CENTER_LAT, CENTER_LON)
    after = r.zcard(KEY)
    nearest = nearest_drivers_redis(CENTER_LAT, CENTER_LON, k=1)
    print(f"count unchanged: {before == after} | driver 0 is now nearest: {nearest[0][1] == 0}")


if __name__ == "__main__":
    for n in (50, 1_000, 10_000):
        test_matches_bruteforce(n)
    test_move()