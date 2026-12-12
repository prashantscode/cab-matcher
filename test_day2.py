import random
from day1_bruteforce import make_drivers, nearest_drivers
from day2_grid import (
    build_grid, nearest_drivers_grid, nearest_drivers_grid_approx, random_rider,
)

def compare(n, trials=100):
    drivers = make_drivers(n)
    grid = build_grid(drivers)
    approx_wrong = exact_wrong = 0
    for _ in range(trials):
        lat, lon = random_rider()
        truth = [i for _, i in nearest_drivers(drivers, lat, lon)]
        if [i for _, i in nearest_drivers_grid_approx(grid, lat, lon)] != truth:
            approx_wrong += 1
        if [i for _, i in nearest_drivers_grid(grid, lat, lon)] != truth:
            exact_wrong += 1
    print(f"{n:>6} drivers: approx wrong {approx_wrong}/{trials} | exact wrong {exact_wrong}/{trials}")

if __name__ == "__main__":
    random.seed(1)
    for n in (50, 1_000, 10_000):
        compare(n)