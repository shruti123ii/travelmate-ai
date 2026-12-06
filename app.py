"""TravelMate AI - Streamlit frontend.  Run with:  streamlit run app.py"""
from datetime import date, timedelta

import streamlit as st

from travelmate import config
from travelmate.agent import Agent
from travelmate.itinerary import render_markdown
from travelmate.llm import LLMError
from travelmate.toolkit import TRAVEL_SYSTEM_PROMPT, build_tools
from travelmate.tools.common import ToolError, geocode_city, reset_call_counter

st.set_page_config(page_title="TravelMate AI", page_icon="✈️", layout="wide")

MAX_REQUESTS_PER_SESSION = 10   # protects your free API quota
PREFERENCES = ["beaches", "nature", "museums and culture", "food and local cuisine", "nightlife",
               "relaxation", "adventure", "family friendly", "vegetarian food",
               "no early mornings", "budget hotels"]

# ------------------------------------------------------------------ setup
if not config.groq_key_is_set():
    st.error("GROQ_API_KEY is missing. Add it to the .env file and restart the app.")
    st.stop()

for key, default in {"requests_used": 0, "answer": None, "history": None,
                     "data": {}, "tool_log": [], "stopped": None}.items():
    st.session_state.setdefault(key, default)


def data_for(name: str) -> list:
    return st.session_state.data.get(name) or []


def build_request(f: dict) -> str:
    text = (f"Plan a {f['days']}-day trip from {f['origin']} to {f['destination']} starting "
            f"{f['start'].isoformat()} for {f['travellers']} traveller(s). "
            f"Total budget: {f['budget']:,.0f} {f['currency']}. Spending style: {f['style']}.")
    if f["prefs"]:
        text += " Preferences: " + ", ".join(f["prefs"]) + "."
    if f["notes"].strip():
        text += " Extra notes: " + f["notes"].strip()
    return text


def run_and_store(message: str) -> None:
    """Run the agent once and keep its structured results for display."""
    if st.session_state.requests_used >= MAX_REQUESTS_PER_SESSION:
        st.error(f"You have used all {MAX_REQUESTS_PER_SESSION} requests for this session. "
                 "Refresh the page to start again.")
        return
    st.session_state.requests_used += 1
    reset_call_counter()
    try:
        with st.spinner("TravelMate is planning your trip... this can take up to a minute."):
            agent = Agent(build_tools(), system_prompt=TRAVEL_SYSTEM_PROMPT, verbose=False)
            result = agent.run(message, history=st.session_state.history)
    except (LLMError, RuntimeError) as exc:
        st.error(str(exc))
        return

    # Keep only the questions and final answers as memory (small and cheap for follow-ups)
    st.session_state.history = [m for m in result.history
                                if m["role"] in ("user", "assistant")
                                and not m.get("tool_calls") and (m.get("content") or "").strip()]
    st.session_state.answer = result.answer
    st.session_state.stopped = result.stopped_reason
    st.session_state.tool_log = [(c["name"], c["ok"]) for c in result.tool_calls]
    for name in {c["name"] for c in result.tool_calls}:
        good = [c["result"] for c in result.tool_calls if c["name"] == name and c["ok"] and c.get("result")]
        if good:   # only replace old data when this run produced new data for the tool
            st.session_state.data[name] = good


# ------------------------------------------------------------------ sidebar form
with st.sidebar:
    st.header("Plan your trip")
    destination = st.text_input("Destination", value="Panaji, Goa, India",
                                help="Use 'City, Region, Country' for the best match.")
    if destination.strip():
        try:
            st.caption(f"📍 Resolved to: {geocode_city(destination)[2]}")
        except (ToolError, RuntimeError):
            st.caption("⚠️ Could not locate this place. Try 'City, Region, Country'.")
    origin = st.text_input("Departure city", value="Pune, Maharashtra, India")
    start = st.date_input("Start date", value=date.today() + timedelta(days=7),
                          min_value=date.today(), max_value=date.today() + timedelta(days=365))
    if start > date.today() + timedelta(days=15):
        st.caption("ℹ️ Weather forecasts only cover the next 16 days.")
    c1, c2 = st.columns(2)
    days = c1.number_input("Days", min_value=1, max_value=14, value=3)
    travellers = c2.number_input("Travellers", min_value=1, max_value=10, value=2)
    c3, c4 = st.columns([1, 2])
    currency = c3.selectbox("Currency", ["INR", "USD", "EUR", "GBP"])
    budget = c4.number_input("Total budget", min_value=0.0, value=60000.0, step=1000.0)
    style = st.selectbox("Spending style", ["budget", "standard", "comfort"], index=1)
    prefs = st.multiselect("Preferences", PREFERENCES, default=["beaches", "no early mornings"])
    notes = st.text_area("Anything else?", placeholder="e.g. we are vegetarian, mobility needs...")
    generate = st.button("Generate trip", type="primary", use_container_width=True)
    st.caption(f"Requests used: {st.session_state.requests_used}/{MAX_REQUESTS_PER_SESSION}")

follow_up = st.chat_input("Ask for changes, e.g. 'make it cheaper' or 'add more food spots'",
                          disabled=st.session_state.answer is None)

# ------------------------------------------------------------------ handle actions
if generate:
    problems = []
    if not destination.strip():
        problems.append("Please enter a destination.")
    if not origin.strip():
        problems.append("Please enter a departure city.")
    if budget <= 0:
        problems.append("Please enter a budget above zero.")
    if problems:
        for p in problems:
            st.sidebar.error(p)
    else:
        st.session_state.history, st.session_state.data = None, {}   # a new trip starts fresh
        run_and_store(build_request({"days": int(days), "origin": origin.strip(),
                                     "destination": destination.strip(), "start": start,
                                     "travellers": int(travellers), "budget": budget,
                                     "currency": currency, "style": style,
                                     "prefs": prefs, "notes": notes}))
elif follow_up:
    run_and_store(follow_up)

# ------------------------------------------------------------------ main area
st.title("✈️ TravelMate AI")
st.caption("An AI travel planner. It suggests plans only and never books or pays for anything.")
st.info("**Flights and hotels are sample data** (mock prices, not real availability). "
        "Weather and places come from real sources. Costs other than flights and hotels are estimates.")

if st.session_state.answer is None:
    st.markdown("👈 Fill in the form and press **Generate trip**.")
    st.stop()

budget_result = (data_for("calculate_budget") or [None])[-1]
if budget_result:
    cur = budget_result["currency"]
    m1, m2, m3 = st.columns(3)
    m1.metric("Estimated total", f"{cur} {budget_result['total_estimated']:,.0f}")
    m2.metric("Your budget", f"{cur} {budget_result['budget']:,.0f}")
    m3.metric("Remaining", f"{cur} {budget_result['remaining']:,.0f}")
    if budget_result["within_budget"]:
        st.success("This plan is within your budget.")
    else:
        st.warning("This plan is over your budget. See the suggestions in the Summary or Cost tab.")

tab_summary, tab_flights, tab_hotels, tab_plan, tab_cost, tab_weather = st.tabs(
    ["Summary", "Flights", "Hotels", "Itinerary", "Cost breakdown", "Weather"])

with tab_summary:
    if st.session_state.stopped != "finished":
        st.warning("The agent stopped before finishing. Try a simpler request or press Generate trip again.")
    st.markdown(st.session_state.answer)
    with st.expander("What the agent did"):
        for name, ok in st.session_state.tool_log:
            st.write(("✅ " if ok else "❌ ") + name)

with tab_flights:
    results = data_for("search_flights")
    if not results:
        st.info("No flight results yet.")
    for r in results:
        first = r["options"][0]
        st.markdown(f"**{first['origin']} → {first['destination']}**, {first['date']}")
        st.dataframe([{"Airline": o["airline"], "Departs": o["departure_time"], "Stops": o["stops"],
                       "Per person": o["price_per_person"], "Total": o["total_price"],
                       "Currency": o["currency"]} for o in r["options"]], hide_index=True)
        st.caption("⚠️ " + r["data_source"])

with tab_hotels:
    results = data_for("search_hotels")
    if not results:
        st.info("No hotel results yet.")
    for r in results:
        st.markdown(f"**Hotels in {r['city']}**, check-in {r['check_in']}")
        if r["options"]:
            st.dataframe([{"Hotel": o["name"], "Stars": o["stars"],
                           "Per night (per room)": o["price_per_night_per_room"], "Rooms": o["rooms"],
                           "Nights": o["nights"], "Total": o["total_price"], "Currency": o["currency"]}
                          for o in r["options"]], hide_index=True)
        else:
            st.write(r["note"])
        st.caption("⚠️ " + r["data_source"])

with tab_plan:
    plans = data_for("create_itinerary")
    if not plans:
        st.info("No itinerary yet.")
    else:
        plan = plans[-1]
        st.markdown(render_markdown(plan["days"]))
        for note in plan["notes"]:
            st.caption("ℹ️ " + note)
        st.caption(plan["data_source"])

with tab_cost:
    if not budget_result:
        st.info("No cost breakdown yet.")
    else:
        st.dataframe([{"Item": i["label"], "Amount": i["amount"], "Type": i["kind"]}
                      for i in budget_result["items"]], hide_index=True)
        st.write(f"**Total: {budget_result['currency']} {budget_result['total_estimated']:,.0f}**  "
                 f"({budget_result['percent_of_budget_used']}% of budget, "
                 f"{budget_result['currency']} {budget_result['cost_per_person']:,.0f} per person)")
        for note in budget_result["notes"]:
            st.caption("ℹ️ " + note)

with tab_weather:
    forecasts = data_for("get_weather")
    if not forecasts:
        st.info("No weather forecast available for these dates.")
    for w in forecasts:
        st.markdown(f"**{w['city']}**")
        if w["days"]:
            st.dataframe([{"Date": d["date"], "Summary": d["summary"], "High °C": d["high_c"],
                           "Low °C": d["low_c"], "Rain chance %": d["rain_chance_percent"]}
                          for d in w["days"]], hide_index=True)
        else:
            st.write(w.get("note", "No forecast."))
        st.caption(w["data_source"])
    st.caption("Places: Geoapify, © OpenStreetMap contributors. Weather: Open-Meteo.com.")