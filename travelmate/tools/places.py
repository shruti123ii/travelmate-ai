"""Real places (attractions, food, museums...) from Geoapify, built on OpenStreetMap data."""
from travelmate import config
from travelmate.tools.common import ToolError, geocode_city, get_json

PLACES_URL = "https://api.geoapify.com/v2/places"
SEARCH_RADIUS_METRES = 10000

# Friendly names the agent uses -> Geoapify category codes
CATEGORIES = {
    "attractions": "tourism.attraction",
    "food": "catering.restaurant",
    "museums": "entertainment.museum",
    "parks": "leisure.park",
    "beaches": "beach",
}


def search_places(city: str, category: str = "attractions", limit: int = 8) -> dict:
    if not config.GEOAPIFY_API_KEY:
        raise ToolError("GEOAPIFY_API_KEY is not set in .env, so places cannot be searched.")
    if category not in CATEGORIES:
        raise ToolError(f"Unknown category '{category}'. Choose from: {list(CATEGORIES)}")
    limit = max(1, min(int(limit), 15))

    lat, lon, label = geocode_city(city)
    data = get_json(PLACES_URL, {
        "categories": CATEGORIES[category],
        "filter": f"circle:{lon},{lat},{SEARCH_RADIUS_METRES}",   # note: longitude first!
        "bias": f"proximity:{lon},{lat}",
        "limit": limit * 2,   # ask for extra, because some results have no name
        "apiKey": config.GEOAPIFY_API_KEY,
    })

    places = []
    for feature in data.get("features") or []:
        props = feature.get("properties") or {}
        if not props.get("name"):
            continue
        places.append({
            "name": props["name"],
            "address": props.get("formatted"),
            "distance_from_city_centre_m": props.get("distance"),
            "lat": props.get("lat"),      # for the map in the app (never sent to the AI)
            "lon": props.get("lon"),
        })
        if len(places) >= limit:
            break

    return {
        "data_source": "Geoapify Places (real data, (c) OpenStreetMap contributors)",
        "city": label,
        "category": category,
        "places": places,
        "note": "Opening hours and ticket prices are NOT included. Do not invent them.",
    }