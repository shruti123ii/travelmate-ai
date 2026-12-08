"""Flight search. Uses Duffel TEST MODE when a test token is set, otherwise MOCK sample data."""
import random
import zlib
from datetime import date

from travelmate import config, offers
from travelmate.tools import duffel
from travelmate.tools.common import ToolError

MOCK_LABEL = "MOCK SAMPLE DATA - not real prices, schedules or availability"
DUFFEL_LABEL = ("DUFFEL TEST MODE - real API, but test airlines (such as Duffel Airways) with "
                "made-up schedules and prices. Bookings are test bookings.")
MAX_DUFFEL_OPTIONS = 5
RATE_FROM_INR = {"INR": 1, "USD": 0.012, "EUR": 0.011, "GBP": 0.0095}   # rough, for sample data only

AIRLINES = [  # (name, price multiplier, stops, departure time)
    ("Sample Budget Air", 1.0, 1, "06:15"),
    ("Sample Air", 1.25, 0, "10:30"),
    ("Sample Premium Air", 1.8, 0, "17:45"),
]


def search_flights(origin: str, destination: str, date_: str,
                   travellers: int = 1, currency: str = "INR") -> dict:
    try:
        day = date.fromisoformat(date_)
    except (TypeError, ValueError):
        raise ToolError("Date must be in YYYY-MM-DD format.")
    currency = (currency or "INR").upper()
    if currency not in RATE_FROM_INR:
        raise ToolError(f"Supported currencies: {list(RATE_FROM_INR)}")
    travellers = max(1, min(int(travellers or 1), 9 if config.flight_provider() == "duffel" else 20))
    if config.flight_provider() == "duffel":
        if day < date.today():
            raise ToolError("That date is in the past.")
        return _search_duffel(origin, destination, date_, travellers, currency)
    return _search_mock(origin, destination, date_, travellers, currency)


def _search_mock(origin: str, destination: str, date_: str, travellers: int, currency: str) -> dict:
    # Same route and date always give the same sample prices (stable for testing)
    rng = random.Random(zlib.crc32(f"{origin.lower()}|{destination.lower()}|{date_}".encode()))
    base_inr = rng.randint(3500, 9000)
    id_key = f"{origin.lower()}|{destination.lower()}|{date_}|{travellers}|{currency}"
    tag = format(zlib.crc32(id_key.encode()), "08X")   # makes every option id unique to its search

    options = []
    for i, (airline, multiplier, stops, depart) in enumerate(AIRLINES, start=1):
        per_person = round(base_inr * multiplier * RATE_FROM_INR[currency], 0 if currency == "INR" else 2)
        options.append({
            "id": f"MOCK-FL-{tag}-{i}", "airline": airline, "origin": origin, "destination": destination,
            "date": date_, "departure_time": depart, "stops": stops,
            "price_per_person": per_person, "total_price": round(per_person * travellers, 2),
            "currency": currency,
        })
    params = {"origin": origin, "destination": destination, "date_": date_,
              "travellers": travellers, "currency": currency}
    offers.register("flight", options, params)
    # _search_params lets a saved trip re-register these sample options later (the model never sees it)
    return {"data_source": MOCK_LABEL, "travellers": travellers, "options": options,
            "note": "One-way sample fares. Test bookings only.", "_search_params": params}

def _hhmm(iso_datetime: str) -> str:
    return (iso_datetime or "")[11:16]


def _search_duffel(origin: str, destination: str, date_: str, travellers: int, currency: str) -> dict:
    """Real Duffel search in TEST mode. Prices are shown in the user's currency (approximately)
    and the exact Duffel amount is kept for booking and for the price re-check."""
    origin_code, _ = duffel.resolve_iata(origin)
    destination_code, _ = duffel.resolve_iata(destination)
    if origin_code == destination_code:
        raise ToolError("Origin and destination use the same airport.")
    data = duffel.request("POST", "/air/offer_requests",
                          body={"slices": [{"origin": origin_code, "destination": destination_code,
                                            "departure_date": date_}],
                                "passengers": [{"type": "adult"} for _ in range(travellers)],
                                "cabin_class": "economy", "max_connections": 1},
                          params={"return_offers": "true", "supplier_timeout": 20000})
    raw = [o for o in (data or {}).get("offers") or [] if not o.get("live_mode")]   # never live offers
    raw.sort(key=lambda o: float(o.get("total_amount") or "inf"))

    options, fx_missing = [], False
    for o in raw[:MAX_DUFFEL_OPTIONS]:
        segments = (o.get("slices") or [{}])[0].get("segments") or []
        if not segments:
            continue
        provider_total = float(o["total_amount"])
        provider_currency = o["total_currency"]
        total = duffel.convert(provider_total, provider_currency, currency)
        if total is None:
            fx_missing, total, shown_currency = True, provider_total, provider_currency
        else:
            shown_currency = currency
        options.append({
            "id": o["id"], "airline": (o.get("owner") or {}).get("name", "Unknown airline"),
            "origin": origin, "destination": destination, "origin_code": origin_code,
            "destination_code": destination_code, "date": date_,
            "departure_time": _hhmm(segments[0].get("departing_at")),
            "arrival_time": _hhmm(segments[-1].get("arriving_at")), "stops": len(segments) - 1,
            "price_per_person": round(total / travellers, 2), "total_price": total, "currency": shown_currency,
            "provider": "duffel", "provider_total": provider_total, "provider_total_text": o["total_amount"],
            "provider_currency": provider_currency,
        })
        # Passenger ids are needed to book, but the model does not need to see them.
        offers.register("flight", [dict(options[-1], passenger_ids=[p["id"] for p in o.get("passengers", [])])],
                        {"origin": origin, "destination": destination, "date_": date_,
                         "travellers": travellers, "currency": currency})

    note = "One-way test-mode fares. Test bookings only."
    if fx_missing:
        note += f" Exchange rate unavailable, so prices are in the airline's currency, not {currency}."
    elif options and options[0]["provider_currency"] != currency:
        note += f" Prices converted approximately from {options[0]['provider_currency']}."
    if not options:
        note = "No test-mode flights were found for this route and date."
    return {"data_source": DUFFEL_LABEL, "travellers": travellers, "options": options, "note": note}
