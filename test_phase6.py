"""Phase 6 test. Offline checks + live itinerary:  python test_phase6.py
   Add the full agent run (uses the model):         python test_phase6.py agent"""
import sys
from datetime import date, timedelta

from travelmate import config
from travelmate.budget import calculate_budget
from travelmate.itinerary import build_itinerary, create_itinerary, render_markdown
from travelmate.tools.common import ToolError


def check(label, ok):
    print(("[PASS] " if ok else "[FAIL] ") + label)


today = date.today()
d1 = (today + timedelta(days=3)).isoformat()
d2 = (today + timedelta(days=4)).isoformat()   # day 2 of the trip

print("--- Budget (pure maths, no internet) ---")
b = calculate_budget(2, 3, "INR", 40000, 12000, None, 9000)
for line in b["items"]:
    print(f"   {line['label']:<45} {line['amount']:>9,.0f}  ({line['kind']})")
print(f"   {'TOTAL':<45} {b['total_estimated']:>9,.0f}")
check("total is 48,840", b["total_estimated"] == 48840)
check("line items add up to the total", sum(i["amount"] for i in b["items"]) == b["total_estimated"])
check("flagged as over budget by 8,840", (not b["within_budget"]) and b["remaining"] == -8840)
check("missing return flight is flagged as an assumption", any("assumed" in n for n in b["notes"]))
check("larger budget is within budget", calculate_budget(2, 3, "INR", 60000, 12000, 12000, 9000)["within_budget"])
try:
    calculate_budget(2, 3, "XYZ", 40000, 12000)
    check("bad currency rejected", False)
except ToolError:
    check("bad currency rejected", True)

print("\n--- Itinerary (fake places, no internet) ---")
sights = [{"name": f"Sight {i}", "address": f"Address {i}"} for i in range(1, 9)]
food = [{"name": f"Cafe {i}", "address": f"Street {i}"} for i in range(1, 7)]
rainy = [{"date": d2, "rain_chance_percent": 80}]
plan = build_itinerary(d1, 4, sights, food, [{"name": "Museum A", "address": "Museum Road"}],
                       rainy, ["hate early mornings"])
print(render_markdown(plan))
names = [i["place"] for day in plan for i in day["items"] if i["place"]]
valid = {p["name"] for p in sights + food} | {"Museum A"}
check("4 days planned", len(plan) == 4)
check("no place repeated", len(names) == len(set(names)))
check("every place came from the inputs", set(names) <= valid)
check("day 1 is a light arrival day", plan[0]["items"][0]["activity"].startswith("Arrive"))
check("last day ends with check-out", plan[-1]["items"][-1]["activity"].startswith("Check out"))
check("rainy day 2 starts with the museum", plan[1]["items"][0]["place"] == "Museum A")
check("late start because of 'hate early mornings'", plan[1]["items"][0]["time"] == "10:30")

print("\n--- Itinerary (real places) ---")
if not config.GEOAPIFY_API_KEY:
    print("[SKIP] GEOAPIFY_API_KEY is not set")
else:
    try:
        r = create_itinerary("Panaji, Goa, India", d1, 3, ["beaches", "hate early mornings"])
        print(render_markdown(r["days"]))
        for note in r["notes"]:
            print("Note:", note)
        check("3 real days planned", len(r["days"]) == 3)
    except ToolError as exc:
        print("[FAIL]", exc)

if len(sys.argv) > 1 and sys.argv[1] == "agent":
    from travelmate.agent import Agent
    from travelmate.llm import LLMError
    from travelmate.toolkit import TRAVEL_SYSTEM_PROMPT, build_tools

    print("\n--- Full agent run ---")
    try:
        request = (f"Plan a 3-day Panaji trip from Pune starting {d1} for 2 people, budget 60000 INR. "
                   "We like beaches and hate early mornings. Include return flights, a hotel, "
                   "the total cost and a day-wise itinerary.")
        r = Agent(build_tools(), system_prompt=TRAVEL_SYSTEM_PROMPT).run(request)
        print("\nANSWER:\n", r.answer)
        used = {c["name"] for c in r.tool_calls}
        check("finished normally", r.stopped_reason == "finished")
        check("searched flights and hotels", {"search_flights", "search_hotels"} <= used)
        check("used the budget tool instead of doing maths itself", "calculate_budget" in used)
        check("used the itinerary tool", "create_itinerary" in used)
        check("tells the user the prices are samples",
              "mock" in r.answer.lower() or "sample" in r.answer.lower())
    except (LLMError, RuntimeError) as exc:
        print("[FAIL]", exc)