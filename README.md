#  TravelMate AI

An AI travel-planning agent. Describe a trip and it searches for options, checks the weather, builds a
day-by-day itinerary, calculates a budget, and prepares booking drafts that **only a human can confirm**.

> **Status: learning project.** Flights and hotels use clearly labelled **sample data**, the
> **Duffel API in test mode**, or the **LiteAPI sandbox**. Every booking is a **test booking** (no real reservation, no real payment).

## Features

- Natural-language request parsing, plus a form-based Streamlit app
- Agent loop using Groq tool calling, with step and tool-call limits
- **Real data:** weather (Open-Meteo) and places and restaurants (Geoapify / OpenStreetMap)
- **Flights:** Duffel API in **test mode** when a test token is set, otherwise labelled sample data
- **Hotels:** LiteAPI sandbox (free key), or Duffel Stays in test mode (needs approval), otherwise sample data
- Deterministic budget calculator and itinerary builder (the model never does the maths)
- Human-in-the-loop booking: the AI can only create *drafts*; the Confirm button exists only in the app

## Design and demo mode

- The app uses a dark "adventure" theme: a photo hero with destination cards (pick one to fill in the
  form), trip overview cards, and a day-by-day itinerary timeline. Add your own photos to `assets/`
  (see `assets/README.md`); without them it uses gradients.
- **Demo mode** (toggle in the sidebar) shows a saved trip instantly, without calling the AI. It uses
  `demo/my_demo_trip.json` if you saved one with **Save as demo trip**, otherwise the bundled example
  in `demo/demo_trip.json`. Useful for presentations or when the Groq limit is reached.

## Book on real websites

Each flight and hotel has a link that opens the same search on a real site in a new tab: **Skyscanner**
for flights (exact route, date and travellers; sample flights use a built-in list of city airports) and
**Booking.com** for hotels (by hotel name for real hotels, by city for sample ones). TravelMate only builds the link;
prices there are live and booking there is real, with real payment.

## Accounts and database

- **Sign up / log in** in the sidebar. Passwords are stored only as salted **scrypt** hashes (Python's
  `hashlib`), never as text, and a failed log-in never says whether the username or the password was wrong.
  Five wrong attempts pause log-in for a minute.
- Each account keeps its **trips** (saved automatically, reopened from **My trips**) and its **booking
  drafts and test bookings**, which survive refreshes and restarts. Only the owner can confirm or cancel.
- Live AI trips need an account (`REQUIRE_LOGIN_FOR_LIVE=true`); demo mode never does.
- The database is **SQLite** (`travelmate.db`) by default, through SQLAlchemy. Set `DATABASE_URL` to a
  Postgres address (for example a free Neon or Supabase database) to switch, with no code changes.
- On Streamlit Community Cloud the SQLite file is wiped when the app restarts or redeploys, so use
  Postgres there if accounts must last.
- You stay logged in until you refresh or close the page.

## Safety design

| Safeguard | Purpose |
|---|---|
| The AI has no confirm or book tool | It cannot book, however it is prompted |
| Drafts only from real search results | No booking of invented options |
| Explicit approval checkbox + button | No accidental bookings |
| Drafts expire, and price is re-checked with the provider | No stale or changed-price bookings |
| Only Duffel **test** tokens and LiteAPI **sandbox** keys are accepted | A live key cannot make a real booking |
| A booking request is never retried after a lost reply (LiteAPI also gets an idempotency reference) | No accidental double bookings |
| Confirmed drafts cannot be confirmed again | No double bookings |
| Audit log without personal data | Traceability and privacy |
| Passenger details never go to the model (only to the provider, to make the test booking) | Privacy |

## Quick start

```bash
git clone https://github.com/YOUR-USERNAME/travelmate-ai.git
cd travelmate-ai
python -m venv venv
venv\Scripts\activate          # Windows. On Mac/Linux: source venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file (see `.env.example`):

```
GROQ_API_KEY=your_groq_key
GROQ_MODEL=openai/gpt-oss-20b
GEOAPIFY_API_KEY=your_geoapify_key
```

Get a Groq key at console.groq.com and a free Geoapify key at myprojects.geoapify.com.

### Optional: Duffel test mode (real flight API, test bookings)

1. Sign up at app.duffel.com, switch the dashboard to **test mode**, and create an access token.
   Test tokens start with `duffel_test_`. The app refuses any other token.
2. Add it to `.env`: `DUFFEL_ACCESS_TOKEN=duffel_test_...`
3. Hotels through Duffel Stays need access approved by Duffel. Once approved, also add
   `DUFFEL_STAYS_ENABLED=true`. Until then, hotels stay on sample data.

In test mode you mostly get **Duffel Airways** (code ZZ), a test airline with made-up schedules and
prices. Bookings use Duffel's unlimited test balance, and you can see them in the dashboard under Orders.
### Optional: LiteAPI sandbox (hotels, test bookings)

1. Create a free account at liteapi.travel and copy the **sandbox** key from the Profile page.
   Sandbox keys start with `sand_`. The app refuses production keys.
2. Add it to `.env`: `LITEAPI_KEY=sand_...` (and `GUEST_NATIONALITY=IN`, or your country code).

Hotels then come from the LiteAPI sandbox (real hotel names, sandbox prices). Bookings are simulated
with a sandbox card and appear in the LiteAPI dashboard in sandbox mode. If Duffel Stays is also
switched on, Duffel is used for hotels instead.

Duffel flight prices are converted approximately to your currency with daily ECB rates
([Frankfurter](https://frankfurter.dev)); Duffel's exact amount is shown on the booking draft.
Check free-tier limits yourself, as they change. Then:

```bash
python check_setup.py      # verify the setup
streamlit run app.py       # start the app
```

### Groq free-tier limits

Groq's free tier allows roughly 8,000 tokens per minute per model, counting the reply allowance too.
To stay under it, the agent sends the model compact tool results (the app keeps the full data), caps
each reply at `MAX_REPLY_TOKENS` (2,500), and shortens older results if a request still gets too big.
If you hit the limit anyway, wait a minute, plan fewer days, or lower these values in `.env`.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q        # offline tests: no internet, no API calls (Duffel is faked)
```

The `test_*.py` scripts in the project root are manual live checks that call the real APIs.

## Project structure

```
app.py                  Streamlit frontend
travelmate/
  config.py             settings and limits
  llm.py                Groq connection
  agent.py              tool-calling loop with safety limits
  toolkit.py            tools and system prompt
  request_parser.py     natural language to structured trip details
  budget.py             cost calculation
  itinerary.py          day-by-day planning
  offers.py, booking.py draft and confirmation gate
  tools/                weather, places, flights, hotels, duffel and liteapi (API clients)
tests/                  offline pytest suite
```

## Data sources and attribution

- Weather: [Open-Meteo.com](https://open-meteo.com). The free API is for non-commercial use.
- Places and geocoding: [Geoapify](https://www.geoapify.com), © OpenStreetMap contributors.
- Flights and hotels (test mode): [Duffel](https://duffel.com). Exchange rates: [Frankfurter](https://frankfurter.dev) (ECB).
- Hotels (sandbox): [LiteAPI](https://www.liteapi.travel) by Nuitee.

## Limitations

- Flight and hotel prices are **sample data**, **Duffel test-mode** or **LiteAPI sandbox** data, not real quotes.
- Provider bookings are for adults only, one-way flights, and the cheapest room offer at a hotel.
- Opening hours and ticket prices are not included for places.
- The app is designed for one local user. A public deployment would need per-user storage.
- Not travel, legal or financial advice.

## Roadmap

- Per-user storage for drafts and audit logs
- Flight-time-aware scheduling improvements

## Licence

MIT, see [LICENSE](LICENSE).