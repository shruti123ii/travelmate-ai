"""Turns a natural-language trip request into structured, validated data."""
import json
import re
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta

from travelmate.llm import chat

MAX_PARSE_ATTEMPTS = 2  # at most 2 model calls per request, to limit API usage

# Details we must have before searching flights and hotels
REQUIRED_FIELDS = ["destination", "origin", "start_date",
                   "duration_days", "budget_amount", "budget_currency"]

QUESTIONS = {
    "destination": "Where would you like to travel to?",
    "origin": "Which city will you be departing from?",
    "start_date": "What date would you like to start the trip? (for example 2026-12-20)",
    "duration_days": "How many days should the trip last, or what is your return date?",
    "budget_amount": "What is your total budget for the trip?",
    "budget_currency": "Which currency is your budget in (for example INR, USD, EUR)?",
}

PROMPT = """You extract travel details from a user's message. Today is {today}.
Return ONLY one JSON object, no other text, with exactly these keys:
{
  "destination": string or null,
  "origin": string or null,
  "start_date": "YYYY-MM-DD" or null,
  "end_date": "YYYY-MM-DD" or null,
  "duration_days": integer or null,
  "travellers": integer or null,
  "budget_amount": number or null,
  "budget_currency": 3-letter ISO code like "INR" or null,
  "preferences": list of short lowercase phrases
}
Rules:
- Use ONLY what the user stated. If something is not stated, use null. Never guess.
- Resolve relative dates ("next Friday") using today's date. If only a month or a vague
  time is given with no specific day, start_date must be null.
- Symbols: ₹ = INR, $ = USD, € = EUR, £ = GBP. A bare number with no currency -> null currency.
- Understand "40k" = 40000 and "1.5 lakh" = 150000. budget_amount is the TOTAL budget.
- preferences are things like "beaches", "vegetarian food", "no early mornings", "budget hotels".
"""


@dataclass
class TripRequest:
    destination: str | None = None
    origin: str | None = None
    start_date: str | None = None
    end_date: str | None = None
    duration_days: int | None = None
    travellers: int = 1
    budget_amount: float | None = None
    budget_currency: str | None = None
    preferences: list[str] = field(default_factory=list)

    def missing_fields(self) -> list[str]:
        return [f for f in REQUIRED_FIELDS if getattr(self, f) in (None, "")]


@dataclass
class ParseResult:
    trip: TripRequest
    missing: list[str]
    question: str | None            # what to ask the user, if anything is missing
    notes: list[str] = field(default_factory=list)  # warnings to show the user
    error: str | None = None


# ---------- small helpers that clean up values ----------
def _text(value):
    if value is None:
        return None
    s = str(value).strip()
    return s or None


def _number(value):
    try:
        return float(str(value).replace(",", "")) if value not in (None, "") else None
    except ValueError:
        return None


def _date(value):
    s = _text(value)
    if not s:
        return None
    try:
        return date.fromisoformat(s)
    except ValueError:
        return None


def _extract_json(text: str) -> dict:
    """Find the JSON object inside the model's reply, even if it adds extra words."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("no JSON found in the model's reply")
    return json.loads(match.group(0))


def _clean(data: dict) -> tuple[TripRequest, list[str]]:
    """Validate what the model returned. Python is the judge, not the model."""
    notes, today = [], date.today()

    start, end = _date(data.get("start_date")), _date(data.get("end_date"))
    if start and start < today:
        notes.append(f"The start date {start} is in the past, so I ignored it.")
        start = None
    if start and end and end < start:
        notes.append("The return date is before the start date, so I ignored it.")
        end = None

    duration = _number(data.get("duration_days"))
    duration = int(duration) if duration else None
    if start and end:
        duration = (end - start).days + 1          # dates win over a stated duration
    if duration is not None and not 1 <= duration <= 30:
        notes.append("Trips must be between 1 and 30 days.")
        duration = None
    if start and duration:
        end = start + timedelta(days=duration - 1)  # always derive the end date
    elif start:
        end = None

    travellers = _number(data.get("travellers"))
    if travellers is None:
        notes.append("Number of travellers not mentioned, so I assumed 1.")
        travellers = 1
    travellers = int(travellers)
    if not 1 <= travellers <= 20:
        notes.append("Travellers must be between 1 and 20, so I assumed 1.")
        travellers = 1

    amount = _number(data.get("budget_amount"))
    if amount is not None and amount <= 0:
        amount = None

    currency = _text(data.get("budget_currency"))
    currency = currency.upper() if currency and len(currency) == 3 and currency.isalpha() else None

    prefs = []
    for item in data.get("preferences") or []:
        p = _text(item)
        if p and p.lower() not in prefs:
            prefs.append(p.lower())

    trip = TripRequest(
        destination=_text(data.get("destination")),
        origin=_text(data.get("origin")),
        start_date=start.isoformat() if start else None,
        end_date=end.isoformat() if end else None,
        duration_days=duration,
        travellers=travellers,
        budget_amount=amount,
        budget_currency=currency,
        preferences=prefs[:10],
    )
    return trip, notes


def build_question(missing: list[str]) -> str | None:
    """Turn the list of missing fields into a friendly question."""
    if not missing:
        return None
    if len(missing) == 1:
        return QUESTIONS[missing[0]]
    lines = "\n".join(f"- {QUESTIONS[f]}" for f in missing)
    return "I need a few more details to plan your trip:\n" + lines


def parse_trip_request(user_text: str, previous: TripRequest | None = None) -> ParseResult:
    """Understand a request. Pass `previous` when the user is changing an existing trip."""
    system = PROMPT.replace("{today}", date.today().strftime("%A, %Y-%m-%d"))
    if previous:
        current = asdict(previous)
        current.pop("end_date", None)  # recomputed from start date + duration
        system += ("\nThe user is CHANGING an existing trip. Current details:\n"
                   + json.dumps(current)
                   + "\nReturn the COMPLETE updated details. Keep existing values unless the user "
                     "changes them. Leave end_date null unless the user states a return date.")

    messages = [{"role": "system", "content": system},
                {"role": "user", "content": user_text}]

    last_error = None
    for _ in range(MAX_PARSE_ATTEMPTS):
        reply = chat(messages, temperature=0, max_tokens=2000)
        try:
            data = _extract_json(reply.content or "")
            break
        except (ValueError, json.JSONDecodeError) as exc:
            last_error = exc
    else:  # both attempts failed
        trip = previous or TripRequest()
        return ParseResult(trip=trip, missing=trip.missing_fields(),
                           question="Sorry, I couldn't understand that. Could you rephrase it?",
                           error=str(last_error))

    trip, notes = _clean(data)
    missing = trip.missing_fields()
    return ParseResult(trip=trip, missing=missing, question=build_question(missing), notes=notes)