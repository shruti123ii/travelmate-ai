"""Hotel search. Uses Duffel Stays in TEST MODE when enabled, otherwise MOCK sample data."""
import math
import random
import zlib
from datetime import date, timedelta

from travelmate import config, offers
from travelmate.tools import duffel
from travelmate.tools.common import ToolError, geocode_city
from travelmate.tools.flights import MOCK_LABEL, RATE_FROM_INR

STAYS_LABEL = ("DUFFEL STAYS TEST MODE - real API in test mode; hotels and prices may be test data. "
               "Bookings are test bookings.")
MAX_STAYS_OPTIONS = 5
SEARCH_RADIUS_KM = 5

TIERS = [  # (name suffix, stars, low INR, high INR per night)
    ("Budget Stay", 2, 1800, 3000),
    ("Comfort Inn", 3, 4000, 6500),
    ("Grand Resort", 5, 9000, 15000),
]


def search_hotels(city: str, check_in: str, nights: int, guests: int = 1,
                  max_price_per_night: float | None = None, currency: str = "INR") -> dict:
    try:
        day = date.fromisoformat(check_in)
    except (TypeError, ValueError):
        raise ToolError("check_in must be in YYYY-MM-DD format.")
    currency = (currency or "INR").upper()
    if currency not in RATE_FROM_INR:
        raise ToolError(f"Supported currencies: {list(RATE_FROM_INR)}")
    nights, guests = max(1, min(int(nights), 30)), max(1, min(int(guests or 1), 20))
    if config.hotel_provider() == "duffel":
        if day < date.today():
            raise ToolError("That check-in date is in the past.")
        return _search_stays(city, day, nights, guests, max_price_per_night, currency)
    rooms = math.ceil(guests / 2)   # assume 2 guests per room
    short_name = city.split(",")[0].strip().title()   # "Panaji, India" -> "Panaji"

    rng = random.Random(zlib.crc32(f"{city.lower()}|{check_in}".encode()))
    id_key = f"{city.lower()}|{check_in}|{nights}|{guests}|{currency}"
    tag = format(zlib.crc32(id_key.encode()), "08X")

    options = []
    for i, (suffix, stars, low, high) in enumerate(TIERS, start=1):
        nightly = round(rng.randint(low, high) * RATE_FROM_INR[currency], 0 if currency == "INR" else 2)
        if max_price_per_night is not None and nightly > float(max_price_per_night):
            continue
        options.append({
            "id": f"MOCK-HT-{tag}-{i}", "name": f"{short_name} {suffix} (sample)", "stars": stars,
            "price_per_night_per_room": nightly, "rooms": rooms, "nights": nights,
            "total_price": round(nightly * nights * rooms, 2), "currency": currency,
        })
    offers.register("hotel", options, {"city": city, "check_in": check_in, "nights": nights,
                                       "guests": guests, "max_price_per_night": max_price_per_night,
                                       "currency": currency})
    result = {"data_source": MOCK_LABEL, "city": city, "check_in": check_in, "options": options,
              "note": "Sample hotels. Test bookings only."}
    if not options:
        result["note"] = "No sample hotels fit under that nightly price."
    return result

def _search_stays(city: str, check_in: date, nights: int, guests: int,
                  max_price_per_night: float | None, currency: str) -> dict:
    """Duffel Stays search (TEST mode). Shows the cheapest rate per hotel."""
    lat, lon, _ = geocode_city(city)
    rooms = math.ceil(guests / 2)
    data = duffel.request("POST", "/stays/search", body={
        "rooms": rooms, "check_in_date": check_in.isoformat(),
        "check_out_date": (check_in + timedelta(days=nights)).isoformat(),
        "guests": [{"type": "adult"} for _ in range(guests)],
        "location": {"radius": SEARCH_RADIUS_KM,
                     "geographic_coordinates": {"latitude": lat, "longitude": lon}}})
    results = data.get("results", []) if isinstance(data, dict) else (data or [])
    results = [r for r in results if r.get("cheapest_rate_total_amount") and not r.get("live_mode")]
    results.sort(key=lambda r: float(r["cheapest_rate_total_amount"]))

    options, fx_missing = [], False
    for r in results:
        provider_total = float(r["cheapest_rate_total_amount"])
        provider_currency = r["cheapest_rate_currency"]
        total = duffel.convert(provider_total, provider_currency, currency)
        shown_currency = currency
        if total is None:
            fx_missing, total, shown_currency = True, provider_total, provider_currency
        nightly = round(total / nights / rooms, 2)
        if max_price_per_night is not None and nightly > float(max_price_per_night):
            continue
        acc = r.get("accommodation") or {}
        options.append({
            "id": r["id"], "name": acc.get("name", "Unnamed hotel"), "stars": acc.get("rating"),
            "price_per_night_per_room": nightly, "rooms": rooms, "nights": nights,
            "total_price": total, "currency": shown_currency, "provider": "duffel",
            "provider_total": provider_total, "provider_currency": provider_currency,
        })
        if len(options) == MAX_STAYS_OPTIONS:
            break
    offers.register("hotel", options, {"city": city, "check_in": check_in.isoformat(), "nights": nights,
                                       "guests": guests, "max_price_per_night": max_price_per_night,
                                       "currency": currency})
    note = "Cheapest rate per hotel, test mode. Test bookings only."
    if fx_missing:
        note += f" Exchange rate unavailable, so prices are in the hotel's currency, not {currency}."
    if not options:
        note = "No test-mode hotels found" + (" under that nightly price." if results else " near this city.")
    return {"data_source": STAYS_LABEL, "city": city, "check_in": check_in.isoformat(),
            "options": options, "note": note}
