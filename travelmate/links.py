"""Links that open a flight or hotel search on a real booking website, in a new tab.

TravelMate only builds the link: the search, the live price and any real booking and payment happen
on that website. Values are URL-encoded, so a name with spaces or symbols can't break the link."""
from datetime import date, timedelta
from urllib.parse import quote, urlencode

EXTERNAL_NOTE = ("Opens a real booking website in a new tab. Prices there are live and will differ from "
                 "TravelMate's sample or test prices, and a booking there is real, with real payment.")


def _city(place: str) -> str:
    return str(place or "").split(",")[0].strip()


def skyscanner_flight(option: dict, travellers: int = 1) -> str | None:
    """Exact route and date on Skyscanner India. Needs airport codes (Duffel results have them)."""
    origin, destination = option.get("origin_code"), option.get("destination_code")
    if not (origin and destination and option.get("date")):
        return None
    day = date.fromisoformat(option["date"]).strftime("%y%m%d")
    return (f"https://www.skyscanner.co.in/transport/flights/{quote(origin.lower())}/{quote(destination.lower())}/"
            f"{day}/?" + urlencode({"adultsv2": max(1, int(travellers or 1))}))


def google_flights(option: dict) -> str | None:
    """A Google Flights search in plain words; works with city names, so sample data gets a link too."""
    origin = option.get("origin_code") or _city(option.get("origin"))
    destination = option.get("destination_code") or _city(option.get("destination"))
    if not (origin and destination and option.get("date")):
        return None
    return "https://www.google.com/travel/flights?" + urlencode(
        {"q": f"one way flights from {origin} to {destination} on {option['date']}"})


def booking_hotel(option: dict, city: str, check_in: str, guests: int | None = None) -> str | None:
    """Booking.com search with dates, guests and rooms filled in. Sample hotels aren't real, so for
    them the search is for the city instead of the hotel's name."""
    if not (city and check_in):
        return None
    rooms = max(1, int(option.get("rooms") or 1))
    nights = max(1, int(option.get("nights") or 1))
    check_out = (date.fromisoformat(check_in) + timedelta(days=nights)).isoformat()
    real_hotel = option.get("provider") in ("liteapi", "duffel")
    query = f"{option.get('name')}, {_city(city)}" if real_hotel and option.get("name") else city
    return "https://www.booking.com/searchresults.html?" + urlencode(
        {"ss": query, "checkin": check_in, "checkout": check_out,
         "group_adults": max(1, int(guests or rooms * 2)), "no_rooms": rooms, "group_children": 0})
