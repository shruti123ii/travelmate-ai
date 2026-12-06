"""MOCK hotel search. Not real prices or availability. Real API comes in Phase 10."""
import math
import random
import zlib
from datetime import date

from travelmate.tools.common import ToolError
from travelmate.tools.flights import MOCK_LABEL, RATE_FROM_INR

TIERS = [  # (name suffix, stars, low INR, high INR per night)
    ("Budget Stay", 2, 1800, 3000),
    ("Comfort Inn", 3, 4000, 6500),
    ("Grand Resort", 5, 9000, 15000),
]


def search_hotels(city: str, check_in: str, nights: int, guests: int = 1,
                  max_price_per_night: float | None = None, currency: str = "INR") -> dict:
    try:
        date.fromisoformat(check_in)
    except (TypeError, ValueError):
        raise ToolError("check_in must be in YYYY-MM-DD format.")
    currency = (currency or "INR").upper()
    if currency not in RATE_FROM_INR:
        raise ToolError(f"Sample data supports only these currencies: {list(RATE_FROM_INR)}")
    nights, guests = max(1, min(int(nights), 30)), max(1, min(int(guests), 20))
    rooms = math.ceil(guests / 2)   # assume 2 guests per room
    short_name = city.split(",")[0].strip().title()   # "Panaji, India" -> "Panaji"

    rng = random.Random(zlib.crc32(f"{city.lower()}|{check_in}".encode()))
    options = []
    for i, (suffix, stars, low, high) in enumerate(TIERS, start=1):
        nightly = round(rng.randint(low, high) * RATE_FROM_INR[currency], 0 if currency == "INR" else 2)
        if max_price_per_night is not None and nightly > float(max_price_per_night):
            continue
        options.append({
            "id": f"MOCK-HT-{i}", "name": f"{short_name} {suffix} (sample)", "stars": stars,
            "price_per_night_per_room": nightly, "rooms": rooms, "nights": nights,
            "total_price": round(nightly * nights * rooms, 2), "currency": currency,
        })
    result = {"data_source": MOCK_LABEL, "city": city, "check_in": check_in, "options": options,
              "note": "Sample hotels. Booking is not available."}
    if not options:
        result["note"] = "No sample hotels fit under that nightly price."
    return result