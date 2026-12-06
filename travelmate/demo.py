"""Demo mode: show a saved trip without calling the AI (for presentations, or when Groq's limit is hit).

demo/my_demo_trip.json  - a trip you saved from the app ('Save as demo trip'); used first if present
demo/demo_trip.json     - the bundled example trip (sample data)"""
import json

from travelmate import config, offers

DEMO_DIR = config.PROJECT_ROOT / "demo"
BUNDLED = DEMO_DIR / "demo_trip.json"
SAVED = DEMO_DIR / "my_demo_trip.json"
KEYS = ("answer", "data", "tool_log", "stopped")


def load() -> dict | None:
    """The saved trip if there is one, else the bundled example. None if neither can be read."""
    for path in (SAVED, BUNDLED):
        try:
            trip = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if all(k in trip for k in KEYS):
            trip = {k: trip[k] for k in KEYS}
            trip["tool_log"] = [tuple(x) for x in trip["tool_log"]]
            _register_sample_options(trip["data"])
            return trip
    return None


def save(trip: dict) -> None:
    DEMO_DIR.mkdir(exist_ok=True)
    clean = {k: trip[k] for k in KEYS}
    SAVED.write_text(json.dumps(clean, ensure_ascii=False, indent=1, default=str), encoding="utf-8")


def _register_sample_options(data: dict) -> None:
    """Sample (mock) options can still be drafted and test-booked from a demo trip, because the sample
    search gives the same results again. Options from Duffel or LiteAPI have expired by now, so they are
    shown but not registered (a draft for them would be refused)."""
    for kind, tool in (("flight", "search_flights"), ("hotel", "search_hotels")):
        for result in data.get(tool) or []:
            options = [o for o in result.get("options", []) if o.get("provider", "mock") == "mock"]
            params = result.get("_search_params")
            if options and params:
                offers.register(kind, options, params)
