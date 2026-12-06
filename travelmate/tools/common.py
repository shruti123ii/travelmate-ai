"""Shared helpers for tools: safe web requests, caching, and an API call budget."""
import time

import requests
from travelmate import config

TIMEOUT_SECONDS = 20
CACHE_SECONDS = 3600     # reuse identical answers for an hour (saves free-tier quota)
MAX_API_CALLS = 60       # most outside API calls per program run

_cache: dict = {}
_calls_made = 0
def reset_call_counter():
    """Start a fresh API-call budget (the app calls this before each request)."""
    global _calls_made
    _calls_made = 0



class ToolError(Exception):
    """A readable error message the agent can understand and pass on."""


def spend_api_call() -> None:
    """Count one outside API call, or refuse if this session's budget is used up."""
    global _calls_made
    if _calls_made >= MAX_API_CALLS:
        raise ToolError("API call limit for this session reached. Restart the app to continue.")
    _calls_made += 1


def get_json(url: str, params: dict | None = None) -> dict:
    """GET a URL and return JSON. Never puts the URL (and so any API key) in error text."""
    key = (url, tuple(sorted((params or {}).items())))
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]

    spend_api_call()
    response = None
    for attempt in range(2):   # try twice before giving up
        try:
            response = requests.get(url, params=params, timeout=TIMEOUT_SECONDS)
            break
        except requests.Timeout:
            if attempt == 1:
                raise ToolError("The data service took too long to respond.")
        except requests.RequestException:
            raise ToolError("Could not reach the data service. Check your internet connection.")

    if response.status_code in (401, 403):
        raise ToolError("The data service rejected the API key. Check it in .env.")
    if response.status_code == 429:
        raise ToolError("Rate limit reached for the data service. Try again later.")
    if not response.ok:
        raise ToolError(f"The data service returned an error (status {response.status_code}).")
    try:
        data = response.json()
    except ValueError:
        raise ToolError("The data service sent a reply that could not be read.")

    _cache[key] = (time.time(), data)
    return data


def geocode_city(city: str) -> tuple[float, float, str]:
    """Place name -> (latitude, longitude, label).
    Uses Geoapify (OpenStreetMap) when a key is set, because it handles towns well; otherwise
    falls back to Open-Meteo's geocoder. Include the region for best results: 'Panaji, Goa, India'."""
    if config.GEOAPIFY_API_KEY:
        try:
            data = get_json("https://api.geoapify.com/v1/geocode/search",
                            {"text": city, "limit": 1, "format": "json",
                             "apiKey": config.GEOAPIFY_API_KEY})
            results = data.get("results") or []
            if results and results[0].get("lat") is not None:
                r = results[0]
                return r["lat"], r["lon"], r.get("formatted") or city
        except ToolError:
            pass   # fall back to the free geocoder below

    name, _, hint = city.partition(",")
    name, hint = name.strip(), hint.strip().lower()
    data = get_json("https://geocoding-api.open-meteo.com/v1/search", {"name": name, "count": 20})
    results = data.get("results") or []
    if hint:
        results = [r for r in results
                   if hint in " ".join(str(r.get(k, "")) for k in ("country", "country_code", "admin1")).lower()]
    if not results:
        raise ToolError(f"Could not find a place called '{city}'.")
    exact = [r for r in results if (r.get("name") or "").lower() == name.lower()]
    r = max(exact or results, key=lambda x: x.get("population") or 0)
    label = ", ".join(x for x in (r.get("name"), r.get("admin1"), r.get("country")) if x)
    return r["latitude"], r["longitude"], label