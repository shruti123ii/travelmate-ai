#  TravelMate AI

An AI travel-planning agent. Describe a trip and it searches for options, checks the weather, builds a
day-by-day itinerary, calculates a budget, and prepares booking drafts that **only a human can confirm**.

> **Status: learning project.** Flights and hotels use clearly labelled **mock data**, and bookings are
> **test bookings** (no real reservation, no payment).

## Features

- Natural-language request parsing, plus a form-based Streamlit app
- Agent loop using Groq tool calling, with step and tool-call limits
- **Real data:** weather (Open-Meteo) and places and restaurants (Geoapify / OpenStreetMap)
- **Mock data:** flights and hotels, labelled as samples everywhere they appear
- Deterministic budget calculator and itinerary builder (the model never does the maths)
- Human-in-the-loop booking: the AI can only create *drafts*; the Confirm button exists only in the app

## Safety design

| Safeguard | Purpose |
|---|---|
| The AI has no confirm or book tool | It cannot book, however it is prompted |
| Drafts only from real search results | No booking of invented options |
| Explicit approval checkbox + button | No accidental bookings |
| Drafts expire, and price is re-checked | No stale or changed-price bookings |
| Confirmed drafts cannot be confirmed again | No double bookings |
| Audit log without personal data | Traceability and privacy |
| Passenger details never go to the model | Privacy |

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
Check free-tier limits yourself, as they change. Then:

```bash
python check_setup.py      # verify the setup
streamlit run app.py       # start the app
```

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest -q        # offline tests: no internet, no API calls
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
  tools/                weather, places, flights (mock), hotels (mock)
tests/                  offline pytest suite
```

## Data sources and attribution

- Weather: [Open-Meteo.com](https://open-meteo.com). The free API is for non-commercial use.
- Places and geocoding: [Geoapify](https://www.geoapify.com), © OpenStreetMap contributors.

## Limitations

- Flight and hotel prices are **sample data**, not real quotes.
- Opening hours and ticket prices are not included for places.
- The app is designed for one local user. A public deployment would need per-user storage.
- Not travel, legal or financial advice.

## Roadmap

- Real flight and hotel search and test-mode bookings through a provider API
- Per-user storage for drafts and audit logs
- Flight-time-aware scheduling improvements

## Licence

MIT, see [LICENSE](LICENSE).