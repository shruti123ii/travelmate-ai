"""Builds a day-by-day plan from REAL places. Python decides the structure, so every place in the
plan came from a search result. The model cannot invent venues here."""
from datetime import date, timedelta

from travelmate.tools import places, weather
from travelmate.tools.common import ToolError

RAIN_THRESHOLD = 60    # rain chance (%) at which we prefer indoor activities
MAX_DAYS = 14
ACTIVITY_MINUTES = 120  # how long we assume one activity takes
AIRPORT_BUFFER = 180    # leave the hotel this many minutes before the return flight


def _mins(hhmm: str) -> int:
    h, m = hhmm.split(":")
    return int(h) * 60 + int(m)


def _clock(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


class _Pool:
    """Hands out places one at a time and never repeats one."""
    def __init__(self, items):
        self._items = list(items)

    def take(self):
        return self._items.pop(0) if self._items else None


def _item(time, activity, place=None):
    return {"time": time, "activity": activity,
            "place": place["name"] if place else None,
            "address": place.get("address") if place else None,
            "lat": place.get("lat") if place else None,
            "lon": place.get("lon") if place else None}


def build_itinerary(start_date, days, attractions, food, indoor=None,
                    weather_days=None, preferences=None, return_departure_time=None) -> list[dict]:
    start = date.fromisoformat(start_date)
    prefs = " ".join(preferences or []).lower()
    morning = "10:30" if ("early" in prefs or "morning" in prefs) else "09:30"
    rain = {w["date"]: (w.get("rain_chance_percent") or 0) for w in (weather_days or [])}
    sights, meals, indoors = _Pool(attractions), _Pool(food), _Pool(indoor or [])
    cutoff = _mins(return_departure_time) - AIRPORT_BUFFER if return_departure_time else None

    plan = []
    for n in range(days):
        day_date = (start + timedelta(days=n)).isoformat()
        rainy = rain.get(day_date, 0) >= RAIN_THRESHOLD

        def sight(time):
            place = (indoors.take() or sights.take()) if rainy else sights.take()
            return _item(time, "Visit" if place else "Free time to explore the area", place)

        def meal(time, name):
            place = meals.take()
            return _item(time, name if place else f"{name} at a local restaurant (choose on the day)", place)

        if days == 1:
            items = [sight(morning), meal("13:00", "Lunch"), sight("15:30"), meal("19:30", "Dinner")]
        elif n == 0:   # arrival day: light
            items = [_item("14:00", "Arrive and check in"), sight("16:00"), meal("19:30", "Dinner")]
        elif n == days - 1:   # departure day: only activities that fit before the flight
            items = []
            for slot_time, kind in ((morning, "sight"), ("13:00", "lunch")):
                if cutoff is None or _mins(slot_time) + ACTIVITY_MINUTES <= cutoff:
                    items.append(sight(slot_time) if kind == "sight" else meal(slot_time, "Lunch"))
            if cutoff is None:
                items.append(_item("15:30", "Check out and head home"))
            else:
                items.append(_item(_clock(max(cutoff, 0)), "Check out and head to the airport"))
        else:
            items = [sight(morning), meal("13:00", "Lunch"), sight("15:30"), meal("19:30", "Dinner")]

        plan.append({"day": n + 1, "date": day_date, "items": items,
                     "weather_note": "Rain likely: indoor options chosen where available." if rainy else None})
    return plan


def render_markdown(plan: list[dict]) -> str:
    """Readable text version of the plan."""
    lines = []
    for day in plan:
        lines.append(f"### Day {day['day']} - {day['date']}")
        if day.get("weather_note"):
            lines.append(f"*{day['weather_note']}*")
        for it in day["items"]:
            where = f" - **{it['place']}**" if it["place"] else ""
            lines.append(f"- {it['time']}  {it['activity']}{where}")
        lines.append("")
    return "\n".join(lines)


def _optional(city, category, limit, notes):
    """Search a nice-to-have category. If it fails, note it and carry on."""
    try:
        return places.search_places(city, category, limit)["places"]
    except ToolError as exc:
        notes.append(f"Could not load {category}: {exc}")
        return []


def create_itinerary(city: str, start_date: str, days: int, preferences: list | None = None,
                     return_departure_time: str | None = None) -> dict:
    """The tool the agent calls: gathers real places and weather, then builds the plan."""
    try:
        days = int(days)
        date.fromisoformat(start_date)
    except (TypeError, ValueError):
        raise ToolError("start_date must be YYYY-MM-DD and days must be a whole number.")
    if not 1 <= days <= MAX_DAYS:
        raise ToolError(f"Trips must be between 1 and {MAX_DAYS} days.")

    prefs = [str(p).lower() for p in (preferences or [])]
    text, notes = " ".join(prefs), []

    if return_departure_time:
        try:
            _mins(return_departure_time)
        except (ValueError, AttributeError):
            notes.append("The return flight time was not understood, so the last day is not adjusted.")
            return_departure_time = None

    attractions = places.search_places(city, "attractions", 12)["places"]   # required
    if "beach" in text:
        attractions = _optional(city, "beaches", 6, notes) + attractions
    if any(w in text for w in ("nature", "park", "outdoor")):
        attractions = attractions + _optional(city, "parks", 5, notes)
    seen, unique = set(), []
    for p in attractions:
        if p["name"] not in seen:
            seen.add(p["name"])
            unique.append(p)
    if not unique:
        raise ToolError(f"No attractions were found for '{city}'.")

    food = _optional(city, "food", 10, notes)
    indoor = _optional(city, "museums", 5, notes)

    weather_days = None
    try:
        end = (date.fromisoformat(start_date) + timedelta(days=days - 1)).isoformat()
        weather_days = weather.get_weather(city, start_date, end)["days"]
    except ToolError as exc:
        notes.append(f"Weather not used: {exc}")

    plan = build_itinerary(start_date, days, unique, food, indoor, weather_days, prefs,
                           return_departure_time)
    if return_departure_time:
        notes.append(f"The last day is shortened to leave {AIRPORT_BUFFER // 60} hours before the "
                     f"{return_departure_time} return flight.")
    return {"data_source": "Real places from Geoapify (OpenStreetMap). The day structure and times are suggestions.",
            "city": city, "days": plan,
            "notes": notes + ["Opening hours were not checked, so confirm before visiting."]}