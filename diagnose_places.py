"""Find out why the places API is failing:  python diagnose_places.py"""
import time

import requests

from travelmate import config
from travelmate.tools.common import geocode_city

key = config.GEOAPIFY_API_KEY
print("Key present:", bool(key), "| length:", len(key))
print("Contains spaces or quotes:", any(c in key for c in " \"'"))

lat, lon, label = geocode_city("Goa")
print("Geocoded:", label, lat, lon, "\n")

tests = [
    ("attractions, limit 10", "tourism.attraction", 10),
    ("attractions, limit 24", "tourism.attraction", 24),
    ("food", "catering.restaurant", 20),
    ("museums", "entertainment.museum", 10),
    ("parks", "leisure.park", 10),
    ("beaches", "beach", 12),
]
for name, category, limit in tests:
    r = requests.get("https://api.geoapify.com/v2/places", timeout=10, params={
        "categories": category, "filter": f"circle:{lon},{lat},10000",
        "bias": f"proximity:{lon},{lat}", "limit": limit, "apiKey": key})
    try:
        body = r.json()
    except ValueError:
        body = {}
    if r.ok:
        detail = f"results: {len(body.get('features', []))}"
    else:
        detail = str(body.get("message") or body.get("error") or r.text)[:150].replace(key, "***")
    print(f"{name:<24} status {r.status_code}  {detail}")
    time.sleep(0.5)   # stay under the free plan's request-rate limit