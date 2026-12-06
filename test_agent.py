"""Phase 4 test: python test_agent.py  (uses MOCK demo tools, not real travel data)"""
from travelmate.agent import Agent, ToolSpec
from travelmate.llm import LLMError


# ---- two demo tools. All data below is MOCK, and labelled that way ----
def get_weather(city: str) -> dict:
    if city.strip().lower() == "atlantis":
        raise ValueError("No weather data available for that city")
    return {"data_source": "MOCK SAMPLE DATA", "city": city, "forecast": "sunny, 30 C, light breeze"}


def search_transport(origin: str, destination: str, mode: str) -> dict:
    prices = {"train": 1200, "flight": 4500, "bus": 900}
    return {"data_source": "MOCK SAMPLE DATA", "origin": origin, "destination": destination,
            "mode": mode, "price_per_person": prices.get(mode, 1000), "currency": "INR"}


TOOLS = [
    ToolSpec("get_weather", "Get the weather forecast for a city.",
             {"type": "object",
              "properties": {"city": {"type": "string", "description": "City name"}},
              "required": ["city"]},
             get_weather),
    ToolSpec("search_transport", "Find the price of travel between two cities by train, flight or bus.",
             {"type": "object",
              "properties": {"origin": {"type": "string"},
                             "destination": {"type": "string"},
                             "mode": {"type": "string", "enum": ["train", "flight", "bus"]}},
              "required": ["origin", "destination", "mode"]},
             search_transport),
]


def check(label, condition):
    print(("[PASS] " if condition else "[FAIL] ") + label)


def banner(title):
    print("\n" + "=" * 60 + "\n" + title)


try:
    banner("TEST 1: the agent chooses and combines tools")
    r = Agent(TOOLS).run("Compare train and flight prices from Pune to Goa, "
                         "and tell me the weather in Goa.")
    print("\nANSWER:", r.answer)
    used = {c["name"] for c in r.tool_calls}
    check("finished normally", r.stopped_reason == "finished")
    check("used the transport tool", "search_transport" in used)
    check("used the weather tool", "get_weather" in used)
    check("mentions that the data is sample data", "mock" in r.answer.lower() or "sample" in r.answer.lower())

    banner("TEST 2: a tool failure is handled, not a crash")
    r = Agent(TOOLS).run("What's the weather in Atlantis?")
    print("\nANSWER:", r.answer)
    check("finished normally", r.stopped_reason == "finished")
    check("the failed tool call was recorded", any(not c["ok"] for c in r.tool_calls))

    banner("TEST 3: the agent asks instead of guessing")
    r = Agent(TOOLS).run("Plan me a trip")
    print("\nANSWER:", r.answer)
    check("no tools called yet", len(r.tool_calls) == 0)
    check("it asked a question", "?" in r.answer)

    banner("TEST 4: the step limit really stops the agent")
    r = Agent(TOOLS, max_steps=1).run("Compare train, bus and flight from Pune to Goa, "
                                      "and check the weather in Goa.")
    print("\nANSWER:", r.answer)
    check("stopped by the step limit", r.stopped_reason == "step_limit")

except LLMError as exc:
    print("[FAIL]", exc)
except RuntimeError as exc:
    print("[FAIL]", exc)