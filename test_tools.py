"""Phase 5 test. Tools only:  python test_tools.py
   Tools + agent (uses the model):  python test_tools.py agent"""
import sys
from datetime import date, timedelta

from travelmate import config
from travelmate.tools import flights, hotels, places, weather
from travelmate.tools.common import ToolError


def check(label, ok):
    print(("[PASS] " if ok else "[FAIL] ") + label)


today = date.today()
d1, d2 = (today + timedelta(days=3)).isoformat(), (today + timedelta(days=5)).isoformat()

print("--- Weather (real, Open-Meteo) ---")
try:
    w = weather.get_weather("Panaji, Goa, India", d1, d2)
    for day in w["days"]:
        print("  ", day)
    check("3 forecast days returned", len(w["days"]) == 3)
except ToolError as exc:
    print("[FAIL]", exc)

try:
    w = weather.get_weather("Panaji, Goa, India", (today + timedelta(days=60)).isoformat(),
                            (today + timedelta(days=62)).isoformat())
    check("far-future dates give a clear note, not made-up weather", w["days"] == [] and "note" in w)
except ToolError as exc:
    print("[FAIL]", exc)

try:
    weather.get_weather("Xyzzyqwertyplace", d1, d2)
    check("unknown city is rejected", False)
except ToolError as exc:
    check(f"unknown city is rejected ({exc})", True)

print("\n--- Places (real, Geoapify) ---")
if not config.GEOAPIFY_API_KEY:
    print("[SKIP] GEOAPIFY_API_KEY is not set in .env")
else:
    try:
        p = places.search_places("Panaji, Goa, India", "attractions", 5)
        for item in p["places"]:
            print("  ", item["name"], "-", item["address"])
        check("found attractions", len(p["places"]) > 0)
        f = places.search_places("Panaji, Goa, India", "food", 3)
        check("found restaurants", len(f["places"]) > 0)
    except ToolError as exc:
        print("[FAIL]", exc)

print("\n--- Flights and hotels (MOCK) ---")
fl = flights.search_flights("Pune", "Panaji, Goa, India", d1, 2, "INR")
check("flights are labelled MOCK", "MOCK" in fl["data_source"])
check("same search gives the same sample results", fl == flights.search_flights("Pune", "Panaji, Goa, India", d1, 2, "INR"))
print("  ", fl["options"][0])
ht = hotels.search_hotels("Panaji, Goa, India", d1, 3, 2, max_price_per_night=5000)
check("hotels are labelled MOCK", "MOCK" in ht["data_source"])
check("price filter respected", all(o["price_per_night_per_room"] <= 5000 for o in ht["options"]))
print("  ", ht["options"][0] if ht["options"] else ht["note"])

if len(sys.argv) > 1 and sys.argv[1] == "agent":
    from travelmate.agent import Agent
    from travelmate.llm import LLMError
    from travelmate.toolkit import TRAVEL_SYSTEM_PROMPT, build_tools

    print("\n--- Agent using the real toolkit ---")
    try:
        request = (f"Suggest a 3-day Panaji trip from Pune starting {d1} for 2 people, "
                   "budget 40000 INR. We like beaches and hate early mornings.")
        r = Agent(build_tools(), system_prompt=TRAVEL_SYSTEM_PROMPT).run(request)
        print("\nANSWER:\n", r.answer)
        used = {c["name"] for c in r.tool_calls}
        check("finished normally", r.stopped_reason == "finished")
        check("checked the weather", "get_weather" in used)
        check("searched flights", "search_flights" in used)
        check("searched hotels", "search_hotels" in used)
        check("tells the user flights/hotels are sample data",
              "mock" in r.answer.lower() or "sample" in r.answer.lower())
    except (LLMError, RuntimeError) as exc:
        print("[FAIL]", exc)