"""TravelMate AI - Streamlit frontend.  Run with:  streamlit run app.py"""
import time
from datetime import date, timedelta

import streamlit as st

from travelmate import auth, booking, config, db, demo, links, llm, ui
from travelmate.agent import Agent
from travelmate.llm import LLMError
from travelmate.toolkit import TRAVEL_SYSTEM_PROMPT, build_tools, trip_completion_check
from travelmate.tools.common import ToolError, geocode_city, reset_call_counter

st.set_page_config(page_title="TravelMate AI", page_icon="✈️", layout="wide", initial_sidebar_state="collapsed")
st.markdown(ui.styles(), unsafe_allow_html=True)

MAX_REQUESTS_PER_SESSION = 10   # protects your free API quota
MAX_LOGIN_FAILS = 5             # then wait LOGIN_PAUSE seconds before trying again
LOGIN_PAUSE = 60
PREFERENCES = ["beaches", "nature", "museums and culture", "food and local cuisine", "nightlife",
               "relaxation", "adventure", "family friendly", "vegetarian food",
               "no early mornings", "budget hotels"]

# ------------------------------------------------------------------ setup
if not config.groq_key_is_set():
    st.warning("GROQ_API_KEY is missing, so only demo mode works. Add the key to .env and restart the app.")
if config.duffel_status() == "refused_live":
    st.error("DUFFEL_ACCESS_TOKEN is a LIVE token. This app only accepts TEST tokens (duffel_test_...), "
             "so it is using sample flights and hotels instead.")
if config.liteapi_status() == "refused_live":
    st.error("LITEAPI_KEY is a PRODUCTION key. This app only accepts SANDBOX keys (sand_...), "
             "so it is not using LiteAPI.")

for key, default in {"requests_used": 0, "answer": None, "history": None, "data": {},
                     "tool_log": [], "stopped": None, "draft_ids": [], "bookings": [],
                     "destination": "Panaji, Goa, India", "hero_start": 0, "is_demo": False,
                     "user": None, "trip_id": None, "trip_title": None, "login_fails": 0,
                     "login_paused_until": 0.0}.items():
    st.session_state.setdefault(key, default)


def user_id() -> int | None:
    return (st.session_state.user or {}).get("id")


TRIP_KEYS = ("answer", "data", "tool_log", "stopped")


def save_current_trip() -> None:
    """Keep the trip in the logged-in account (a new trip is added, a follow-up updates it)."""
    if not user_id() or st.session_state.is_demo or st.session_state.answer is None:
        return
    trip = {k: st.session_state[k] for k in TRIP_KEYS}
    try:
        if st.session_state.trip_id:
            db.update_trip(user_id(), st.session_state.trip_id, trip)
        else:
            st.session_state.trip_id = db.save_trip(user_id(), st.session_state.trip_title or "My trip", trip)
    except Exception:                 # noqa: BLE001 - a database problem must not lose the plan on screen
        st.warning("The trip is shown, but it could not be saved to your account.")


def open_trip(trip_id: int) -> None:
    trip = db.load_trip(user_id(), trip_id)
    if trip is None:
        return
    st.session_state.update({k: trip[k] for k in TRIP_KEYS}, tool_log=[tuple(x) for x in trip["tool_log"]],
                            history=None, draft_ids=[], is_demo=False, trip_id=trip_id)
    demo.register_sample_options(trip["data"])   # sample options can be drafted again


def remove_trip(trip_id: int) -> None:
    db.delete_trip(user_id(), trip_id)
    if st.session_state.trip_id == trip_id:
        st.session_state.trip_id = None


def log_out() -> None:
    for key in ("answer", "history", "trip_id", "trip_title"):
        st.session_state[key] = None
    st.session_state.update(user=None, data={}, tool_log=[], stopped=None, draft_ids=[], is_demo=False)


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
    waiting = st.empty()
    llm.on_wait = lambda s: waiting.info(f"⏳ Groq's free tier allows a limited amount per minute. "
                                         f"Waiting {s:.0f} seconds, then continuing...")
    try:
        with st.spinner("TravelMate is working on it... this can take up to a minute."):
            agent = Agent(build_tools(), system_prompt=TRAVEL_SYSTEM_PROMPT, verbose=False,
                          completion_check=trip_completion_check)
            result = agent.run(message, history=st.session_state.history)
    except (LLMError, RuntimeError) as exc:
        st.error(str(exc))
        return
    finally:
        waiting.empty()
        llm.on_wait = None

    # Keep only questions and final answers as memory (small and cheap for follow-ups)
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
    for r in st.session_state.data.get("prepare_booking", []):   # drafts the assistant prepared
        booking.assign_owner(r["draft_id"], user_id())
        if r["draft_id"] not in st.session_state.draft_ids:
            st.session_state.draft_ids.append(r["draft_id"])
    if result.stopped_reason == "finished":
        save_current_trip()


def prepare_picker(kind: str, results: list, label) -> None:
    """A dropdown plus a button that creates a booking DRAFT (nothing is booked)."""
    options = [o for r in results for o in r["options"]]
    if not options:
        return
    labels = {label(o): o["id"] for o in options}
    choice = st.selectbox(f"Choose a {kind} to prepare for booking", list(labels), key=f"pick_{kind}")
    if st.button("Prepare booking (draft only)", key=f"prep_{kind}"):
        try:
            draft = booking.create_draft(labels[choice], user_id=user_id())
            if draft.id not in st.session_state.draft_ids:
                st.session_state.draft_ids.append(draft.id)
            st.success(f"Draft {draft.id} created. Nothing is booked yet. "
                       "Open the Bookings tab to review and confirm it.")
        except booking.BookingError as exc:
            st.error(str(exc))


# ------------------------------------------------------------------ sidebar form
with st.sidebar:
    if st.session_state.user:
        a1, a2 = st.columns([3, 2])
        a1.markdown(f"👤 **{st.session_state.user['username']}**")
        a2.button("Log out", on_click=log_out, use_container_width=True)
        with st.expander("🗂️ My trips"):
            try:
                my_trips = db.list_trips(user_id())
            except Exception:         # noqa: BLE001
                my_trips = []
                st.caption("Could not load your trips right now.")
            if not my_trips:
                st.caption("Trips you generate are saved here automatically.")
            for t in my_trips:
                st.markdown(f"**{t['title']}**  \n<small>{time.strftime('%d %b %Y, %H:%M', time.localtime(t['created_at']))}"
                            f"</small>", unsafe_allow_html=True)
                o1, o2 = st.columns(2)
                o1.button("Open", key=f"open_{t['id']}", on_click=open_trip, args=(t["id"],),
                          use_container_width=True)
                o2.button("Delete", key=f"del_{t['id']}", on_click=remove_trip, args=(t["id"],),
                          use_container_width=True)
    else:
        with st.expander("👤 Log in or sign up", expanded=False):
            login_tab, signup_tab = st.tabs(["Log in", "Sign up"])
            with login_tab, st.form("login", clear_on_submit=False):
                lu = st.text_input("Username", key="login_user")
                lp = st.text_input("Password", type="password", key="login_pass")
                if st.form_submit_button("Log in", use_container_width=True):
                    wait = st.session_state.login_paused_until - time.time()
                    if wait > 0:
                        st.error(f"Too many attempts. Try again in {wait:.0f} seconds.")
                    else:
                        try:
                            st.session_state.user = auth.log_in(lu, lp)
                            st.session_state.login_fails = 0
                            st.rerun()
                        except auth.AuthError as exc:
                            st.session_state.login_fails += 1
                            if st.session_state.login_fails >= MAX_LOGIN_FAILS:
                                st.session_state.login_paused_until = time.time() + LOGIN_PAUSE
                                st.session_state.login_fails = 0
                            st.error(str(exc))
            with signup_tab, st.form("signup", clear_on_submit=False):
                su = st.text_input("Choose a username", key="signup_user",
                                   help="3 to 30 characters: letters, numbers, dots, dashes, underscores.")
                sp = st.text_input("Password (8+ characters)", type="password", key="signup_pass")
                sp2 = st.text_input("Password again", type="password", key="signup_pass2")
                if st.form_submit_button("Create account", use_container_width=True):
                    try:
                        st.session_state.user = auth.sign_up(su, sp, sp2)
                        st.rerun()
                    except auth.AuthError as exc:
                        st.error(str(exc))
        st.caption("An account saves your trips and bookings. Demo mode works without one.")
    st.divider()
    st.markdown('<div id="plan"></div>', unsafe_allow_html=True)
    st.header("Plan your trip")
    st.markdown('<div class="tm-side-sub">Fill this in, or pick a destination card from the row of photos.</div>',
                unsafe_allow_html=True)
    destination = st.text_input("📍 Destination", key="destination",
                                help="Use 'City, Region, Country' for the best match.")
    if destination.strip():
        try:
            st.caption(f"📍 Resolved to: {geocode_city(destination)[2]}")
        except (ToolError, RuntimeError):
            st.caption("⚠️ Could not locate this place. Try 'City, Region, Country'.")
    origin = st.text_input("🛫 Departure city", value="Pune, Maharashtra, India")
    start = st.date_input("📅 Start date", value=date.today() + timedelta(days=7),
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
    demo_mode = st.toggle("🎬 Demo mode", value=config.DEMO_MODE_DEFAULT or not config.groq_key_is_set(),
                          help="Shows a saved trip instantly, without calling the AI. Handy for presentations "
                               "or when the Groq limit is reached.")
    generate = st.button("Show demo trip" if demo_mode else "Generate trip", type="primary",
                         use_container_width=True)
    requests_counter = st.empty()   # filled in at the end, after this run is counted

follow_up = (st.chat_input("Ask for changes, or say e.g. 'book the 10:30 outbound flight'")
             if st.session_state.answer is not None else None)

# ------------------------------------------------------------------ handle actions
if generate:
    problems = []
    if not destination.strip():
        problems.append("Please enter a destination.")
    if not origin.strip():
        problems.append("Please enter a departure city.")
    if budget <= 0:
        problems.append("Please enter a budget above zero.")
    if demo_mode:
        saved = demo.load()
        if saved is None:
            st.sidebar.error("No demo trip found. Generate a real trip, then press 'Save as demo trip'.")
        else:
            st.session_state.update(saved, history=None, draft_ids=[], is_demo=True)
    elif not config.groq_key_is_set():
        st.sidebar.error("GROQ_API_KEY is missing. Switch on demo mode, or add the key to .env.")
    elif config.REQUIRE_LOGIN_FOR_LIVE and not st.session_state.user:
        st.sidebar.error("Please log in or sign up (top of this sidebar) to plan a live trip. "
                         "Demo mode works without an account.")
    elif problems:
        for p in problems:
            st.sidebar.error(p)
    else:
        st.session_state.is_demo = False
        st.session_state.history, st.session_state.data = None, {}   # a new trip starts fresh
        st.session_state.draft_ids = []
        st.session_state.trip_id = None
        st.session_state.trip_title = f"{destination.strip().split(',')[0]} · {int(days)} days · {start:%d %b %Y}"
        run_and_store(build_request({"days": int(days), "origin": origin.strip(),
                                     "destination": destination.strip(), "start": start,
                                     "travellers": int(travellers), "budget": budget,
                                     "currency": currency, "style": style,
                                     "prefs": prefs, "notes": notes}))
elif follow_up:
    if st.session_state.is_demo:
        st.info("This is a saved demo trip, so follow-up questions are switched off. "
                "Turn off demo mode and press Generate trip to plan live.")
    else:
        run_and_store(follow_up)

# ------------------------------------------------------------------ main area
SOURCE_NAME = {"mock": "sample", "duffel": "Duffel test-mode", "liteapi": "LiteAPI sandbox"}
BADGE = {"mock": "sample data", "duffel": "Duffel test mode", "liteapi": "LiteAPI sandbox"}


def move_hero(step: int) -> None:
    st.session_state.hero_start = (st.session_state.hero_start + step) % len(ui.DESTINATIONS)


def pick_destination() -> None:
    chosen = ui.DESTINATIONS[st.session_state.hero_start]
    st.session_state.destination = chosen["query"]
    st.toast(f"{chosen['name']} is in the trip form. Open it with » at the top left.", icon="✈️")


st.markdown(ui.hero(st.session_state.hero_start, SOURCE_NAME[config.flight_provider()],
                    SOURCE_NAME[config.hotel_provider()], has_trip=st.session_state.answer is not None),
            unsafe_allow_html=True)
with st.container(key="hero_controls"):
    current = ui.DESTINATIONS[st.session_state.hero_start]
    b1, b2, b3 = st.columns(3)
    b1.button("‹", key="hero_prev", on_click=move_hero, args=(-1,), help="Previous destination")
    b2.button("›", key="hero_next", on_click=move_hero, args=(1,), help="Next destination")
    b3.button(f"✈  Plan {current['name']}", key="hero_pick", on_click=pick_destination,
              help=f"Put {current['query']} in the form")
st.markdown(ui.source_badges(BADGE[config.flight_provider()], BADGE[config.hotel_provider()]),
            unsafe_allow_html=True)

requests_counter.caption(f"Requests used: {st.session_state.requests_used}/{MAX_REQUESTS_PER_SESSION}")
if st.session_state.answer is None:
    st.markdown(ui.how_it_works(), unsafe_allow_html=True)
    st.caption("👈 Fill in the form and press **Generate trip**, or switch on **Demo mode** for a saved trip.")
    st.stop()

budget_result = (data_for("calculate_budget") or [None])[-1]
st.markdown(ui.section("Your trip", "Demo trip (saved, no AI calls)" if st.session_state.is_demo
                       else "Planned live by the AI agent", anchor="trip"), unsafe_allow_html=True)
st.markdown(ui.overview(data_for("search_flights"), data_for("search_hotels"), budget_result),
            unsafe_allow_html=True)
st.caption("🔗 The **Book on …** links open a real booking site in a new tab. Prices there are live and will "
           "differ from these test prices, and a booking there is real, with real payment.")
if budget_result and not budget_result["within_budget"]:
    st.warning("This plan is over your budget. See the suggestions in the Summary or Cost tab.")

st.markdown('<div id="trip-tabs"></div>', unsafe_allow_html=True)
tab_summary, tab_flights, tab_hotels, tab_plan, tab_cost, tab_weather, tab_book = st.tabs(
    ["Summary", "Flights", "Hotels", "Itinerary", "Cost breakdown", "Weather", "Bookings"])

with tab_summary:
    if st.session_state.stopped != "finished":
        st.warning("The agent stopped before finishing. Try a simpler request or press Generate trip again.")
    with st.container(key="answer", border=True):
        st.markdown(st.session_state.answer)
    with st.expander("What the agent did"):
        for name, ok in st.session_state.tool_log:
            st.write(("✅ " if ok else "❌ ") + name)
    if not st.session_state.is_demo and st.session_state.stopped == "finished":
        if st.button("💾 Save as demo trip", help="Keep this trip for demo mode (for presentations)."):
            demo.save({k: st.session_state[k] for k in ("answer", "data", "tool_log", "stopped")})
            st.success("Saved. Switch on Demo mode to show it any time, without using the AI.")

with tab_flights:
    results = data_for("search_flights")
    if not results:
        st.info("No flight results yet.")
    for r in results:
        if not r["options"]:
            st.write(r.get("note", "No flights found."))
            continue
        first = r["options"][0]
        st.markdown(f"**{first['origin']} → {first['destination']}**, {first['date']}")
        st.dataframe([{"Airline": o["airline"], "Departs": o["departure_time"],
                       "Arrives": o.get("arrival_time", ""), "Stops": o["stops"],
                       "Per person": o["price_per_person"], "Total": o["total_price"],
                       "Currency": o["currency"],
                       "Skyscanner": links.skyscanner_flight(o, r.get("travellers"))} for o in r["options"]],
                     hide_index=True,
                     column_config={"Skyscanner": st.column_config.LinkColumn("Skyscanner", display_text="Open ↗")})
        st.caption("⚠️ " + r["data_source"] + "  " + r.get("note", ""))
    if results:
        st.caption("🔗 " + links.EXTERNAL_NOTE)
    prepare_picker("flight", results, lambda o: (
        f"{o['origin']} → {o['destination']} {o['date']} {o['departure_time']} "
        f"{o['airline']} - {o['currency']} {o['total_price']:,.0f}"))

with tab_hotels:
    results = data_for("search_hotels")
    if not results:
        st.info("No hotel results yet.")
    for r in results:
        st.markdown(f"**Hotels in {r['city']}**, check-in {r['check_in']}")
        if r["options"]:
            st.dataframe([{"Hotel": o["name"], "Stars": o["stars"], "Room": o.get("room", ""),
                           "Per night (per room)": o["price_per_night_per_room"], "Rooms": o["rooms"],
                           "Nights": o["nights"], "Total": o["total_price"], "Currency": o["currency"],
                           "Booking.com": links.booking_hotel(o, r["city"], r["check_in"], r.get("guests"))}
                          for o in r["options"]], hide_index=True,
                         column_config={"Booking.com": st.column_config.LinkColumn("Booking.com",
                                                                                  display_text="Open ↗")})
        else:
            st.write(r["note"])
        st.caption("⚠️ " + r["data_source"] + "  " + r.get("note", ""))
    if results:
        st.caption("🔗 " + links.EXTERNAL_NOTE)
    prepare_picker("hotel", results, lambda o: (
        f"{o['name']} - {o['currency']} {o['total_price']:,.0f} total"))

with tab_plan:
    plans = data_for("create_itinerary")
    if not plans:
        st.info("No itinerary yet.")
    else:
        plan = plans[-1]
        points = links.map_points(plan)
        if points:
            st.map([p | {"colour": ui.day_colour(p["day"])} for p in points],
                   latitude="lat", longitude="lon", color="colour", size=60, height=360)
            st.markdown(" ".join(f"<span style='color:{ui.day_colour(d)};font-weight:700'>● Day {d}</span>"
                                 for d in sorted({p["day"] for p in points})), unsafe_allow_html=True)
        st.markdown(ui.timeline(plan), unsafe_allow_html=True)
        st.caption("📍 Map links open Google Maps in a new tab (free, no API key). "
                   "Each day's route link gives directions through that day's stops in order.")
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

with tab_book:
    st.warning("**Test mode.** Confirming here creates a test booking only: no real reservation and no "
               "real payment. Nothing is booked until you press the Confirm button yourself.")
    if config.flight_provider() != "mock" or config.hotel_provider() != "mock":
        st.caption("Traveller details are sent only to the booking provider (test mode) to make the test "
                   "booking. They are never sent to the AI model or written to the audit log.")
    if st.session_state.user:
        drafts = booking.list_user_drafts(user_id())     # every trip's drafts and bookings
        st.caption(f"Showing all drafts and test bookings for **{st.session_state.user['username']}**.")
    else:
        drafts = [d for d in (booking.get_draft(i) for i in st.session_state.draft_ids) if d]
        st.caption("Log in to keep your drafts and bookings after you close the page.")
    pending = [d for d in drafts if d.status == "pending"]
    if not drafts:
        st.info("No booking drafts yet. Ask the assistant (for example 'book the 10:30 outbound flight') "
                "or use **Prepare booking** in the Flights and Hotels tabs.")

    for d in pending:
        with st.container(border=True):
            st.markdown(f"**{d.title}**")
            st.write(f"Total: **{d.currency} {d.total_price:,.0f}**  ·  Draft {d.id}  ·  "
                     f"expires at {time.strftime('%H:%M', time.localtime(d.expires_at))}")
            if d.provider != "mock" and d.provider_currency != d.currency:
                st.caption(f"The provider charges exactly {d.provider_currency} {d.provider_total:,.2f} "
                           f"(test balance). The {d.currency} amount is an approximate conversion.")
            name = st.text_input("Lead traveller's full name", key=f"name_{d.id}")
            email = st.text_input("Email address", key=f"email_{d.id}")
            details = {"name": name, "email": email}
            if d.travellers_needed:   # the provider needs these details (sent only to the provider)
                details["phone_number"] = st.text_input("Phone number with country code",
                                                        placeholder="+919876543210", key=f"phone_{d.id}")
                details["travellers"] = []
                fields = d.traveller_fields
                for n in range(d.travellers_needed):
                    st.markdown(f"Guest for room {n + 1}" if d.provider == "liteapi"
                                else f"Traveller {n + 1} (as on their ID)")
                    c = iter(st.columns(2 + len(fields)))
                    t = {"given_name": next(c).text_input("First name", key=f"gn_{d.id}_{n}"),
                         "family_name": next(c).text_input("Last name", key=f"fn_{d.id}_{n}")}
                    if "born_on" in fields:
                        born = next(c).date_input("Date of birth", value=None, key=f"dob_{d.id}_{n}",
                                                  min_value=date(1900, 1, 1), max_value=date.today())
                        t["born_on"] = born.isoformat() if born else ""
                    if "title" in fields:
                        t["title"] = next(c).selectbox("Title", booking.TITLES, key=f"ti_{d.id}_{n}")
                    if "gender" in fields:
                        t["gender"] = next(c).selectbox("Gender", booking.GENDERS, key=f"ge_{d.id}_{n}",
                                                        format_func={"m": "Male", "f": "Female"}.get)
                    details["travellers"].append(t)
            approved = st.checkbox(f"I have reviewed this and approve a TEST booking for "
                                   f"{d.currency} {d.total_price:,.0f}.", key=f"ok_{d.id}")
            b1, b2 = st.columns(2)
            if b1.button("Confirm test booking", key=f"confirm_{d.id}", type="primary", disabled=not approved):
                try:
                    with st.spinner("Re-checking the price and placing the test booking..."):
                        booking.confirm_booking(d.id, details, user_confirmed=approved, user_id=user_id())
                    st.rerun()
                except booking.BookingError as exc:
                    st.error(str(exc))
            if b2.button("Cancel draft", key=f"cancel_{d.id}"):
                try:
                    booking.cancel_draft(d.id, user_id=user_id())
                except booking.BookingError as exc:
                    st.error(str(exc))
                st.rerun()

    for d in drafts:
        if d.status in ("expired", "cancelled", "price_changed", "unavailable"):
            st.caption(f"{d.title}: {d.status.replace('_', ' ')}. Prepare a new draft if you still want it.")
        elif d.status == "check_needed":
            st.warning(f"{d.title}: we could not tell whether this test booking went through. "
                       f"Check the bookings in your {d.provider.title()} dashboard before trying again.")

    for d in drafts:
        if d.status == "confirmed":
            st.success(f"✅ {d.title}  ·  {d.currency} {d.total_price:,.0f}  ·  Confirmation {d.confirmation_code}")
            st.caption(booking.NOTICES.get(d.provider, booking.MOCK_NOTICE))
