"""Why are there no places?   python diagnose_city.py "Panaji, India" """
import sys
import time

import requests

from travelmate import config
from travelmate.tools.common import geocode_city, get_json

query = " ".join(sys.argv[1:]) or "Panaji, India"
name = query.split(",")[0].strip()

print(f'Open-Meteo candidates for "{name}":')
data = get_json("https://geocoding-api.open-meteo.com/v1/search", {"name": name, "count": 10})
for r in data.get("results") or []:
    print(f"  {r['name']:<16} {str(r.get('admin1')):<18} {str(r.get('country')):<10} "
          f"lat {r['latitude']:.3f}  lon {r['longitude']:.3f}  pop {r.get('population')}")

lat, lon, label = geocode_city(query)
print(f"\nChosen: {label}  (lat {lat}, lon {lon})")
print("For reference, Panaji in Goa is near lat 15.5, lon 73.8\n")

for radius in (10000, 30000):
    for category in ("tourism.attraction", "tourism.sights", "tourism", "catering.restaurant", "beach"):
        r = requests.get("https://api.geoapify.com/v2/places", timeout=20, params={
            "categories": category, "filter": f"circle:{lon},{lat},{radius}",
            "bias": f"proximity:{lon},{lat}", "limit": 20, "apiKey": config.GEOAPIFY_API_KEY})
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.ok:
            detail = f"results: {len(body.get('features', []))}"
        else:
            detail = str(body.get("message") or body.get("error") or "")[:100].replace(config.GEOAPIFY_API_KEY, "***")
        print(f"radius {radius:>5} m  {category:<22} status {r.status_code}  {detail}")
        time.sleep(0.4)