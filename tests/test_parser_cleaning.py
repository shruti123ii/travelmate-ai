from datetime import date, timedelta

from travelmate.request_parser import _clean, build_question

FUTURE = date.today() + timedelta(days=10)


def test_past_start_date_is_ignored():
    trip, notes = _clean({"destination": "Goa", "start_date": "2000-01-01"})
    assert trip.start_date is None and any("past" in n for n in notes)


def test_dates_determine_duration():
    trip, _ = _clean({"start_date": FUTURE.isoformat(),
                      "end_date": (FUTURE + timedelta(days=4)).isoformat(), "duration_days": 99})
    assert trip.duration_days == 5


def test_invalid_travellers_and_currency_are_cleaned():
    trip, _ = _clean({"travellers": 500, "budget_currency": "rupees", "budget_amount": -5})
    assert trip.travellers == 1 and trip.budget_currency is None and trip.budget_amount is None


def test_missing_fields_become_questions():
    trip, _ = _clean({"destination": "Goa"})
    assert "origin" in trip.missing_fields()
    assert "?" in build_question(trip.missing_fields())


def test_complete_request_has_nothing_missing():
    trip, _ = _clean({"destination": "Goa", "origin": "Pune", "start_date": FUTURE.isoformat(),
                      "duration_days": 3, "budget_amount": 40000, "budget_currency": "inr"})
    assert trip.missing_fields() == [] and trip.budget_currency == "INR"