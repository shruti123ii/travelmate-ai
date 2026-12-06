import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

from travelmate import agent as agent_module
from travelmate import booking, offers
from travelmate.agent import Agent
from travelmate.toolkit import build_tools
from travelmate.tools import flights, hotels

D = (date.today() + timedelta(days=5)).isoformat()
PASSENGER = {"name": "Asha Verma", "email": "asha@example.com"}


@pytest.fixture(autouse=True)
def clean(monkeypatch, tmp_path):
    booking._DRAFTS.clear()
    offers.clear()
    monkeypatch.setattr(booking, "AUDIT_LOG", tmp_path / "audit.log")   # never touch the real log


@pytest.fixture
def flight_id():
    return flights.search_flights("Pune", "Panaji", D, 2, "INR")["options"][1]["id"]


def test_option_ids_are_unique_across_searches():
    out = flights.search_flights("Pune", "Panaji", D, 2, "INR")["options"]
    back = flights.search_flights("Panaji", "Pune", D, 2, "INR")["options"]
    assert not {o["id"] for o in out} & {o["id"] for o in back}


def test_unknown_offer_cannot_be_drafted():
    with pytest.raises(booking.BookingError):
        booking.create_draft("MOCK-FL-MADE-UP")


def test_draft_copies_the_price_from_the_search(flight_id):
    draft = booking.create_draft(flight_id)
    assert draft.status == "pending" and draft.total_price == offers.lookup(flight_id)["option"]["total_price"]


def test_same_option_gives_the_same_pending_draft(flight_id):
    assert booking.create_draft(flight_id).id == booking.create_draft(flight_id).id


def test_hotels_can_be_drafted_too():
    hotel_id = hotels.search_hotels("Panaji, Goa, India", D, 3, 2)["options"][0]["id"]
    assert booking.create_draft(hotel_id).kind == "hotel"


def test_prepare_booking_tool_only_makes_a_draft(flight_id):
    result = booking.prepare_booking(flight_id)
    assert result["status"] == "DRAFT_ONLY_NOT_BOOKED"
    assert booking.get_draft(result["draft_id"]).status == "pending"


def test_confirmation_needs_explicit_approval(flight_id):
    draft = booking.create_draft(flight_id)
    for not_approved in (False, None, "yes", 1):
        with pytest.raises(booking.BookingError):
            booking.confirm_booking(draft.id, PASSENGER, user_confirmed=not_approved)
    assert booking.get_draft(draft.id).status == "pending"


def test_passenger_details_are_validated(flight_id):
    draft = booking.create_draft(flight_id)
    for bad in ({"name": "", "email": "a@b.co"}, {"name": "Asha Verma", "email": "nope"}, {}):
        with pytest.raises(booking.BookingError):
            booking.confirm_booking(draft.id, bad, user_confirmed=True)
    assert booking.get_draft(draft.id).status == "pending"


def test_successful_test_booking(flight_id):
    draft = booking.create_draft(flight_id)
    record = booking.confirm_booking(draft.id, PASSENGER, user_confirmed=True)
    assert record["confirmation_code"].startswith("MOCK-") and "TEST BOOKING" in record["notice"]
    assert booking.get_draft(draft.id).status == "confirmed"


def test_cannot_book_twice(flight_id):
    draft = booking.create_draft(flight_id)
    booking.confirm_booking(draft.id, PASSENGER, user_confirmed=True)
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, PASSENGER, user_confirmed=True)


def test_cancelled_draft_cannot_be_booked(flight_id):
    draft = booking.create_draft(flight_id)
    booking.cancel_draft(draft.id)
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, PASSENGER, user_confirmed=True)


def test_expired_draft_cannot_be_booked(flight_id):
    draft = booking.create_draft(flight_id, now=1000.0)
    late = 1000.0 + booking.DRAFT_TTL_SECONDS + 1
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, PASSENGER, user_confirmed=True, now=late)
    assert booking.get_draft(draft.id, now=late).status == "expired"


def test_price_change_blocks_the_booking(flight_id, monkeypatch):
    draft = booking.create_draft(flight_id)
    monkeypatch.setattr(booking, "_current_total", lambda d: d.total_price + 500)
    with pytest.raises(booking.PriceChangedError):
        booking.confirm_booking(draft.id, PASSENGER, user_confirmed=True)
    assert booking.get_draft(draft.id).status == "price_changed"


def test_unavailable_option_blocks_the_booking(flight_id, monkeypatch):
    draft = booking.create_draft(flight_id)
    monkeypatch.setattr(booking, "_current_total", lambda d: None)
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, PASSENGER, user_confirmed=True)
    assert booking.get_draft(draft.id).status == "unavailable"


def test_audit_log_records_events_but_no_personal_data(flight_id):
    draft = booking.create_draft(flight_id)
    booking.confirm_booking(draft.id, PASSENGER, user_confirmed=True)
    log = booking.AUDIT_LOG.read_text()
    assert "draft_created" in log and "confirmed" in log
    assert "Asha" not in log and "example.com" not in log


def test_ai_toolkit_has_no_way_to_confirm():
    names = {t.name for t in build_tools()}
    assert "prepare_booking" in names
    assert not any("confirm" in n or n.startswith("book") for n in names)


def test_model_cannot_confirm_even_if_it_tries(flight_id, monkeypatch):
    draft = booking.create_draft(flight_id)
    attempt = SimpleNamespace(content="", tool_calls=[SimpleNamespace(
        id="x", function=SimpleNamespace(name="confirm_booking",
                                         arguments=json.dumps({"draft_id": draft.id, "user_confirmed": True})))])
    replies = [attempt, SimpleNamespace(content="done", tool_calls=None)]
    monkeypatch.setattr(agent_module, "chat", lambda messages, tools=None, **kw: replies.pop(0))
    result = Agent(build_tools(), verbose=False).run("book it now")
    assert result.tool_calls[0]["ok"] is False
    assert booking.get_draft(draft.id).status == "pending"