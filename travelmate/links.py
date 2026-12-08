"""Links that open a flight or hotel search on a real booking website, in a new tab.

TravelMate only builds the link: the search, the live price and any real booking and payment happen
on that website. Values are URL-encoded, so a name with spaces or symbols can't break the link."""
from datetime import date, timedelta
from urllib.parse import quote, urlencode

EXTERNAL_NOTE = ("Opens a real booking website in a new tab. Prices there are live and will differ from "
                 "TravelMate's sample or test prices, and a booking there is real, with real payment.")


def _city(place: str) -> str:
    return str(place or "").split(",")[0].strip()


# Main airport for common cities, used when a result has no airport codes (sample data).
AIRPORTS = {
    "pune": "PNQ", "mumbai": "BOM", "delhi": "DEL", "new delhi": "DEL", "bengaluru": "BLR", "bangalore": "BLR",
    "chennai": "MAA", "kolkata": "CCU", "hyderabad": "HYD", "ahmedabad": "AMD", "jaipur": "JAI", "kochi": "COK",
    "goa": "GOI", "panaji": "GOI", "manali": "KUU", "nagpur": "NAG", "lucknow": "LKO", "varanasi": "VNS",
    "paris": "CDG", "london": "LHR", "dubai": "DXB", "tokyo": "HND", "bali": "DPS", "denpasar": "DPS",
    "singapore": "SIN", "bangkok": "BKK", "kathmandu": "KTM", "colombo": "CMB", "male": "MLE",
    "new york": "JFK", "sydney": "SYD", "rome": "FCO", "barcelona": "BCN", "amsterdam": "AMS",
    "istanbul": "IST", "kuala lumpur": "KUL", "hong kong": "HKG", "seoul": "ICN", "zurich": "ZRH",
}


def airport_code(option: dict, side: str) -> str | None:
    """The result's own airport code, or the main airport of a known city."""
    return option.get(f"{side}_code") or AIRPORTS.get(_city(option.get(side)).lower())


def skyscanner_flight(option: dict, travellers: int = 1) -> str | None:
    """Exact route, date and travellers on Skyscanner India. None if an airport is unknown."""
    origin, destination = airport_code(option, "origin"), airport_code(option, "destination")
    if not (origin and destination and option.get("date")):
        return None
    try:
        day = date.fromisoformat(str(option["date"])).strftime("%y%m%d")
    except ValueError:
        return None                                   # a bad date gives no link, never a broken one
    return (f"https://www.skyscanner.co.in/transport/flights/{quote(origin.lower())}/{quote(destination.lower())}/"
            f"{day}/?" + urlencode({"adultsv2": max(1, int(travellers or 1))}))


def booking_hotel(option: dict, city: str, check_in: str, guests: int | None = None) -> str | None:
    """Booking.com search with dates, guests and rooms filled in. Sample hotels aren't real, so for
    them the search is for the city instead of the hotel's name."""
    if not (city and check_in):
        return None
    rooms = max(1, int(option.get("rooms") or 1))
    nights = max(1, int(option.get("nights") or 1))
    try:
        check_out = (date.fromisoformat(str(check_in)) + timedelta(days=nights)).isoformat()
    except ValueError:
        return None
    real_hotel = option.get("provider") in ("liteapi", "duffel")
    query = f"{option.get('name')}, {_city(city)}" if real_hotel and option.get("name") else city
    return "https://www.booking.com/searchresults.html?" + urlencode(
        {"ss": query, "checkin": check_in, "checkout": check_out,
         "group_adults": max(1, int(guests or rooms * 2)), "no_rooms": rooms, "group_children": 0})


# ------------------------------------------------------------------ Google Maps (no API key needed)
MAPS_SEARCH = "https://www.google.com/maps/search/?"
MAPS_DIRECTIONS = "https://www.google.com/maps/dir/?"
MAX_WAYPOINTS = 3      # Google's advice for links opened on phones


def _place_query(item: dict, city: str = "") -> str | None:
    """'Name, address' finds the exact place; the city is added when there's no address."""
    name = str(item.get("place") or "").strip()
    if not name:
        return None
    where = str(item.get("address") or "").strip() or _city(city)
    return f"{name}, {where}" if where and where.lower() not in name.lower() else name


def google_maps_place(item: dict, city: str = "") -> str | None:
    """Opens one itinerary stop in Google Maps. None for stops with no place (e.g. 'Free time')."""
    query = _place_query(item, city)
    return MAPS_SEARCH + urlencode({"api": 1, "query": query}) if query else None


def google_maps_day_route(items: list, city: str = "") -> str | None:
    """Directions through a day's stops, in order. Needs at least two places."""
    stops = [q for q in (_place_query(i, city) for i in items or []) if q]
    stops = list(dict.fromkeys(stops))                 # the same place twice adds nothing
    if len(stops) < 2:
        return None
    middle = stops[1:-1][:MAX_WAYPOINTS]
    params = {"api": 1, "origin": stops[0], "destination": stops[-1]}
    if middle:
        params["waypoints"] = "|".join(middle)
    return MAPS_DIRECTIONS + urlencode(params)


def map_points(plan: dict) -> list[dict]:
    """Stops that have coordinates, for the map in the Itinerary tab."""
    points = []
    for day in plan.get("days", []):
        for item in day.get("items", []):
            try:
                lat, lon = float(item["lat"]), float(item["lon"])
            except (KeyError, TypeError, ValueError):
                continue
            if -90 <= lat <= 90 and -180 <= lon <= 180:
                points.append({"day": int(day.get("day", 0)), "time": item.get("time"),
                               "place": item.get("place"), "lat": lat, "lon": lon})
    return points
