import math
import random
import time
import heapq

# Center of our fake city (Indore)
CENTER_LAT, CENTER_LON = 22.7196, 75.8577

def haversine_km(lat1, lon1, lat2, lon2):
    """Distance between two GPS points on a sphere, in km."""
    R = 6371.0  # Earth's radius
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dphi = p2 - p1
    dlmb = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dlmb / 2) ** 2
    return 2 * R * math.asin(math.sqrt(a))

def make_drivers(n):
    """Scatter n drivers randomly around the city center."""
    return [
        {
            "id": i,
            "lat": CENTER_LAT + random.uniform(-0.15, 0.15),
            "lon": CENTER_LON + random.uniform(-0.15, 0.15),
        }
        for i in range(n)
    ]

def nearest_drivers(drivers, rider_lat, rider_lon, k=5):
    """Check EVERY driver, return the k closest."""
    return heapq.nsmallest(
        k,
        ((haversine_km(rider_lat, rider_lon, d["lat"], d["lon"]), d["id"]) for d in drivers),
    )

if __name__ == "__main__":
    for n in (1_000, 10_000, 100_000):
        drivers = make_drivers(n)
        start = time.perf_counter()
        result = nearest_drivers(drivers, CENTER_LAT, CENTER_LON)
        ms = (time.perf_counter() - start) * 1000
        print(f"{n:>7} drivers -> {ms:7.1f} ms | closest: {result[0][1]} at {result[0][0]:.2f} km")