"""Bundles all travel tools into ToolSpecs the agent can use."""
import copy

from travelmate.agent import DEFAULT_SYSTEM_PROMPT, ToolSpec
from travelmate.budget import calculate_budget
from travelmate.itinerary import create_itinerary
from travelmate.tools import flights, hotels, places, weather

TRAVEL_SYSTEM_PROMPT = DEFAULT_SYSTEM_PROMPT + """
Extra rules for this app:
- Flight and hotel results are MOCK SAMPLE DATA. Always tell the user they are samples, not real prices.
- Weather and places come from real sources. Places have no opening hours or ticket prices:
  never invent them. If you estimate a cost, label it clearly as an estimate.
- Weather forecasts only cover about 16 days ahead. If there is none, say so.
- Respect the user's preferences (for example, avoid early departures if they dislike early mornings).
- If the user gives a start date and a trip length, work out the return date yourself
  (start date + days - 1). Do not ask for it. Only ask about details that cannot be worked out.
- When calling tools, always write places as "City, Country" (for example "Pune, India"),
  inferring the country from context such as the departure city or currency. Ask if it is unclear.
- Tools need a specific city, not a state or region. For a state such as Goa, use its main city
  (for example "Panaji, India") and mention that choice to the user.
- Follow this order: flights (outbound and return), one hotel search, create_itinerary,
  then calculate_budget, then write the final answer. Do not repeat searches with changed filters.
- NEVER add up costs yourself. Call calculate_budget with the total prices from the chosen flight
  and hotel results, and report what it returns.
- Present the itinerary returned by create_itinerary clearly. Do not invent extra venues.
-If the trip is over budget, say so plainly and suggest the ideas from the budget notes.
- Pass ALL the user's preferences, in their own words (for example "hate early mornings"), to create_itinerary.
- Pick flights that fit the user's preferences. If they dislike early mornings, do not choose a departure before 09:00.
- Only set max_price_per_night if the user gave a nightly limit. Never invent constraints.
- Use only numbers returned by tools. For ways to save money, use the notes returned by calculate_budget.
  Do not invent prices or savings.
- Use the exact trip dates from the tool results. Do not change them.
- If the user asks for a change, call the tools again as needed and give the full updated plan. .- Use the exact same destination text (for example "Panaji, India") in every tool call.
- If a tool fails, retry it at most once with a small change. Otherwise stop, tell the user plainly
  what failed, and continue with the information you do have. Do not search endlessly.
  - When calling create_itinerary, pass the departure_time of the chosen return flight as return_departure_time."""

STR = {"type": "string"}
DATE = {"type": "string", "description": "Date as YYYY-MM-DD"}
CURRENCY = {"type": "string", "description": "INR, USD, EUR or GBP"}


def _base_tools() -> list[ToolSpec]:
    return [
        ToolSpec("get_weather",
                 "Get the real weather forecast for a city between two dates (within the next 16 days).",
                 {"type": "object",
                  "properties": {"city": STR, "start_date": DATE, "end_date": DATE},
                  "required": ["city", "start_date", "end_date"]},
                 weather.get_weather),
        ToolSpec("search_places",
                 "Find real places in a city: attractions, food, museums, parks or beaches. "
                 "Returns names and addresses only (no prices or opening hours).",
                 {"type": "object",
                  "properties": {"city": STR,
                                 "category": {"type": "string",
                                              "enum": ["attractions", "food", "museums", "parks", "beaches"]},
                                 "limit": {"type": "integer", "description": "How many results, 1 to 15"}},
                  "required": ["city"]},
                 places.search_places),
        ToolSpec("search_flights",
                 "Search one-way flights between two cities on a date. Returns MOCK sample fares. "
                 "Call it twice (outbound and return) for a round trip.",
                 {"type": "object",
                  "properties": {"origin": STR, "destination": STR, "date_": DATE,
                                 "travellers": {"type": "integer"}, "currency": CURRENCY},
                  "required": ["origin", "destination", "date_"]},
                 flights.search_flights),
        ToolSpec("search_hotels",
                 "Search hotels in a city. Returns MOCK sample prices.",
                 {"type": "object",
                  "properties": {"city": STR, "check_in": DATE,
                                 "nights": {"type": "integer"}, "guests": {"type": "integer"},
                                 "max_price_per_night": {"type": "number"}, "currency": CURRENCY},
                  "required": ["city", "check_in", "nights"]},
                 hotels.search_hotels),
        ToolSpec("calculate_budget",
                 "Calculate the full estimated trip cost and compare it with the budget. Use this for ALL "
                 "totals. Pass the total_price values from the chosen flight and hotel results.",
                 {"type": "object",
                  "properties": {"travellers": {"type": "integer"},
                                 "days": {"type": "integer", "description": "Trip length in days"},
                                 "currency": CURRENCY,
                                 "budget_amount": {"type": "number", "description": "The user's total budget"},
                                 "flight_outbound_total": {"type": "number"},
                                 "flight_return_total": {"type": "number"},
                                 "hotel_total": {"type": "number"},
                                 "style": {"type": "string", "enum": ["budget", "standard", "comfort"]}},
                  "required": ["travellers", "days", "currency", "budget_amount", "flight_outbound_total"]},
                 calculate_budget),
        ToolSpec("create_itinerary",
                 "Build a day-by-day itinerary from real places and the weather forecast.",
                 {"type": "object",
                   "properties": {"city": STR, "start_date": DATE,
                                 "days": {"type": "integer"},
                                 "preferences": {"type": "array", "items": {"type": "string"}},
                                 "return_departure_time": {"type": "string",
                                                           "description": "Return flight departure time, HH:MM"}},
                  "required": ["city", "start_date", "days"]},
                 create_itinerary),
    ]


def _allow_null_for_optional(tools: list[ToolSpec]) -> list[ToolSpec]:
    """Models sometimes send null for optional inputs. Allow it instead of failing."""
    for tool in tools:
        params = copy.deepcopy(tool.parameters)   # copy, so shared dicts like CURRENCY stay untouched
        required = params.get("required", [])
        for name, spec in params["properties"].items():
            if name in required:
                continue
            if isinstance(spec.get("type"), str):
                spec["type"] = [spec["type"], "null"]
            if "enum" in spec:
                spec["enum"] = spec["enum"] + [None]
        tool.parameters = params
    return tools


def build_tools() -> list[ToolSpec]:
    return _allow_null_for_optional(_base_tools())