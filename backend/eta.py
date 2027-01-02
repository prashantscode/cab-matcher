"""Day 14: estimate how long a driver needs to reach the rider (ETA), in minutes.

We have no road map here, so the ETA is a simple model with two honest ingredients:
  1. Roads are not straight lines: the road distance is about DETOUR times the straight-line distance.
  2. Traffic is slower near the city centre than on the outskirts.
It is an estimate to rank drivers, not a promise. A real system would ask a routing engine
(OSRM, Google Routes) or use live traffic. The matching code below would not change: only
`eta_minutes` would be swapped.
"""
import math

CENTER = (22.7196, 75.8577)     # Indore, the same centre the simulator uses
DETOUR = 1.3                    # typical road-distance / straight-line ratio in a city
SLOW_KMH = 15.0                 # speed at the centre
FAST_KMH = 30.0                 # speed 5 km or more from the centre
RAMP_KM = 5.0


def haversine_km(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * 6371.0088 * math.asin(math.sqrt(a))


def speed_kmh(lat, lon):
    """Average speed around a point: SLOW at the centre, rising in a straight line to FAST at RAMP_KM."""
    d = haversine_km(lat, lon, *CENTER)
    return SLOW_KMH + (FAST_KMH - SLOW_KMH) * min(d / RAMP_KM, 1.0)


def eta_minutes(driver_lat, driver_lon, rider_lat, rider_lon):
    """Minutes for the driver to reach the rider: road distance / average of the two end speeds."""
    road_km = haversine_km(driver_lat, driver_lon, rider_lat, rider_lon) * DETOUR
    avg_speed = (speed_kmh(driver_lat, driver_lon) + speed_kmh(rider_lat, rider_lon)) / 2
    return road_km / avg_speed * 60
