"""Hotel search. Uses Duffel Stays in TEST MODE when enabled, otherwise MOCK sample data."""
import math
import random
import zlib
from datetime import date, timedelta

from travelmate import config, offers
from travelmate.tools import duffel, liteapi
from travelmate.tools.common import ToolError, geocode_city
from travelmate.tools.flights import MOCK_LABEL, RATE_FROM_INR

STAYS_LABEL = ("DUFFEL STAYS TEST MODE - real API in test mode; hotels and prices may be test data. "
               "Bookings are test bookings.")
LITEAPI_LABEL = ("LITEAPI SANDBOX - real hotels from LiteAPI's sandbox; prices are sandbox data, not "
                 "real quotes. Bookings are simulated test bookings.")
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
    if config.hotel_provider() == "liteapi":
        if day < date.today():
            raise ToolError("That check-in date is in the past.")
        return _search_liteapi(city, day, nights, guests, max_price_per_night, currency)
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
    params = {"city": city, "check_in": check_in, "nights": nights, "guests": guests,
              "max_price_per_night": max_price_per_night, "currency": currency}
    offers.register("hotel", options, params)
    result = {"data_source": MOCK_LABEL, "city": city, "check_in": check_in, "guests": guests, "options": options,
              "note": "Sample hotels. Test bookings only.", "_search_params": params}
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
    return {"data_source": STAYS_LABEL, "city": city, "check_in": check_in.isoformat(), "guests": guests,
            "options": options, "note": note}


def _search_liteapi(city: str, check_in: date, nights: int, guests: int,
                    max_price_per_night: float | None, currency: str) -> dict:
    """LiteAPI sandbox search near the city centre. Prices come back in the user's currency."""
    lat, lon, _ = geocode_city(city)
    rooms = math.ceil(guests / 2)
    occupancies = [{"adults": 2} for _ in range(guests // 2)] + ([{"adults": 1}] if guests % 2 else [])
    reply = liteapi.request("POST", liteapi.SEARCH_URL, "/hotels/rates", full=True, body={
        "checkin": check_in.isoformat(), "checkout": (check_in + timedelta(days=nights)).isoformat(),
        "currency": currency, "guestNationality": config.GUEST_NATIONALITY, "occupancies": occupancies,
        "latitude": lat, "longitude": lon, "radius": SEARCH_RADIUS_KM * 1000,
        "maxRatesPerHotel": 1, "includeHotelData": True, "limit": 30, "timeout": 15})
    info = {h.get("id"): h for h in (reply or {}).get("hotels") or [] if isinstance(h, dict)}

    priced = []
    for hotel in (reply or {}).get("data") or []:
        for offer in hotel.get("roomTypes") or []:
            rate = offer.get("offerRetailRate") or {}
            if rate.get("amount") is not None and offer.get("offerId"):
                priced.append((float(rate["amount"]), rate.get("currency") or currency, hotel, offer))
    priced.sort(key=lambda x: x[0])

    options, seen = [], set()
    for amount, cur, hotel, offer in priced:
        if hotel.get("hotelId") in seen:
            continue                                   # cheapest offer per hotel only
        nightly = round(amount / nights / rooms, 2)
        if max_price_per_night is not None and nightly > float(max_price_per_night):
            continue
        seen.add(hotel.get("hotelId"))
        meta = info.get(hotel.get("hotelId"), {})
        room = ((offer.get("rates") or [{}])[0]).get("name") or ""
        options.append({
            "id": offer["offerId"], "name": meta.get("name") or f"Hotel {hotel.get('hotelId')}",
            "stars": meta.get("starRating") or meta.get("stars") or meta.get("rating"), "room": room,
            "price_per_night_per_room": nightly, "rooms": rooms, "nights": nights,
            "total_price": round(amount, 2), "currency": cur, "provider": "liteapi",
            "provider_total": round(amount, 2), "provider_currency": cur,
        })
        if len(options) == MAX_STAYS_OPTIONS:
            break
    offers.register("hotel", options, {"city": city, "check_in": check_in.isoformat(), "nights": nights,
                                       "guests": guests, "max_price_per_night": max_price_per_night,
                                       "currency": currency, "rooms": rooms})
    note = "Cheapest room per hotel, LiteAPI sandbox. Test bookings only."
    if not options:
        note = "No sandbox hotels found" + (" under that nightly price." if priced else " near this city.")
    return {"data_source": LITEAPI_LABEL, "city": city, "check_in": check_in.isoformat(), "guests": guests,
            "options": options, "note": note}
