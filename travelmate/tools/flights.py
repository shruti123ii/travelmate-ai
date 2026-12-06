"""MOCK flight search. Not real prices, schedules or availability. Real API comes in Phase 10."""
import random
import zlib
from datetime import date

from travelmate.tools.common import ToolError

MOCK_LABEL = "MOCK SAMPLE DATA - not real prices, schedules or availability"
RATE_FROM_INR = {"INR": 1, "USD": 0.012, "EUR": 0.011, "GBP": 0.0095}   # rough, for sample data only

AIRLINES = [  # (name, price multiplier, stops, departure time)
    ("Sample Budget Air", 1.0, 1, "06:15"),
    ("Sample Air", 1.25, 0, "10:30"),
    ("Sample Premium Air", 1.8, 0, "17:45"),
]


def search_flights(origin: str, destination: str, date_: str,
                   travellers: int = 1, currency: str = "INR") -> dict:
    try:
        date.fromisoformat(date_)
    except (TypeError, ValueError):
        raise ToolError("Date must be in YYYY-MM-DD format.")
    currency = (currency or "INR").upper()
    if currency not in RATE_FROM_INR:
        raise ToolError(f"Sample data supports only these currencies: {list(RATE_FROM_INR)}")
    travellers = max(1, min(int(travellers), 20))

    # Same inputs always give the same sample results (stable for testing)
    rng = random.Random(zlib.crc32(f"{origin.lower()}|{destination.lower()}|{date_}".encode()))
    base_inr = rng.randint(3500, 9000)
    options = []
    for i, (airline, multiplier, stops, depart) in enumerate(AIRLINES, start=1):
        per_person = round(base_inr * multiplier * RATE_FROM_INR[currency], 0 if currency == "INR" else 2)
        options.append({
            "id": f"MOCK-FL-{i}", "airline": airline, "origin": origin, "destination": destination,
            "date": date_, "departure_time": depart, "stops": stops,
            "price_per_person": per_person, "total_price": round(per_person * travellers, 2),
            "currency": currency,
        })
    return {"data_source": MOCK_LABEL, "travellers": travellers, "options": options,
            "note": "One-way sample fares. Booking is not available."}