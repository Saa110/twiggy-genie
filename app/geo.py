import math

from .config import RULES

# Centre of each city's restaurants in the dataset; used when a user has no exact location.
CITY_CENTRES = {
    "Bengaluru": (12.9680, 77.5871),
    "Chennai": (13.0689, 80.2747),
    "Delhi": (28.6225, 77.2146),
    "Hyderabad": (17.3892, 78.4804),
    "Mumbai": (19.0590, 72.8782),
    "Pune": (18.5116, 73.8745),
}
_ALIASES = {"bangalore": "Bengaluru", "new delhi": "Delhi", "bombay": "Mumbai", "madras": "Chennai"}


def normalize_city(value: str) -> str | None:
    key = " ".join(value.lower().split())
    return _ALIASES.get(key) or next((c for c in CITY_CENTRES if c.lower() == key), None)


def distance_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Straight-line (haversine) distance."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * 6371 * math.asin(math.sqrt(h))


def eta_minutes(prep_minutes: int, km: float) -> int:
    return math.ceil(prep_minutes + km / RULES.rider_kmph * 60)


def delivery_fee(subtotal: int, km: float) -> int:
    if subtotal > RULES.free_delivery_above:
        return 0
    return round(RULES.delivery_base + RULES.delivery_per_km * km)
