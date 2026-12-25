"""A tiny gazetteer: place names a rider might say -> (lat, lon) in Indore.

The coordinates are approximate (good to a few hundred metres), which is fine for
"which drivers are near here?". Verify any you care about on a map.
"""
import re

PLACES = {
    "rajwada": (22.7196, 75.8577),
    "vijay nagar": (22.7533, 75.8937),
    "palasia": (22.7244, 75.8839),
    "bhawarkuan": (22.6939, 75.8678),
    "railway station": (22.7184, 75.8675),
    "airport": (22.7218, 75.8011),
}


def find_place(text):
    """Return (name, lat, lon) for the longest known place name in text, or None."""
    low = text.lower()
    hits = [name for name in PLACES if re.search(rf"\b{re.escape(name)}\b", low)]
    if not hits:
        return None
    name = max(hits, key=len)
    lat, lon = PLACES[name]
    return name, lat, lon


def known_places():
    return sorted(PLACES)
