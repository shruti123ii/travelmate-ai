"""Phase 3 test: python test_parser.py"""
import json
from dataclasses import asdict
from datetime import date, timedelta

from travelmate.llm import LLMError
from travelmate.request_parser import parse_trip_request


def show(title, text, result):
    print("=" * 60)
    print(title)
    print(f'User says: "{text}"')
    print(json.dumps(asdict(result.trip), indent=2))
    print("Missing:", result.missing or "nothing")
    if result.question:
        print("Agent would ask:", result.question)
    for note in result.notes:
        print("Note:", note)


def check(label, condition):
    print(("[PASS] " if condition else "[FAIL] ") + label)


try:
    start = date.today() + timedelta(days=30)

    # Test 1: a complete request
    text1 = (f"Plan 5 days in Goa from Mumbai starting {start}, budget ₹40,000 for 2 people. "
             "We love beaches and seafood, and hate early mornings.")
    r1 = parse_trip_request(text1)
    show("TEST 1: complete request", text1, r1)
    t = r1.trip
    check("nothing missing", r1.missing == [])
    check("destination is Goa", (t.destination or "").lower() == "goa")
    check("origin is Mumbai", (t.origin or "").lower() == "mumbai")
    check("5 days", t.duration_days == 5)
    check("2 travellers", t.travellers == 2)
    check("budget 40000 INR", t.budget_amount == 40000 and t.budget_currency == "INR")

    # Test 2: a vague request should trigger questions, not guesses
    text2 = "I want to go somewhere warm"
    r2 = parse_trip_request(text2)
    show("TEST 2: vague request", text2, r2)
    check("asks about destination", "destination" in r2.missing)
    check("asks about origin", "origin" in r2.missing)

    # Test 3: changing an existing trip
    text3 = "Make it 7 days, raise the budget to ₹60,000 and add vegetarian food"
    r3 = parse_trip_request(text3, previous=r1.trip)
    show("TEST 3: modify the Goa trip", text3, r3)
    check("still Goa", (r3.trip.destination or "").lower() == "goa")
    check("now 7 days", r3.trip.duration_days == 7)
    check("budget 60000", r3.trip.budget_amount == 60000)
    check("vegetarian preference added", any("vegetarian" in p for p in r3.trip.preferences))

except LLMError as exc:
    print("[FAIL]", exc)
except RuntimeError as exc:
    print("[FAIL]", exc)