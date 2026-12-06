"""Duffel test-mode integration, tested OFFLINE against a fake Duffel server."""
import json
from datetime import date, timedelta

import pytest
import requests

from travelmate import booking, config, offers
from travelmate.tools import common, duffel, flights, hotels

D = (date.today() + timedelta(days=10)).isoformat()
TOKEN = "duffel_test_fake_token_for_tests"
ADULT = {"title": "ms", "gender": "f", "given_name": "Asha", "family_name": "Verma", "born_on": "1995-04-12"}
ADULT2 = {"title": "mr", "gender": "m", "given_name": "Ravi", "family_name": "Verma", "born_on": "1993-01-30"}
LEAD = {"name": "Asha Verma", "email": "asha@example.com", "phone_number": "+919876543210",
        "travellers": [ADULT, ADULT2]}


def _offer(oid, amount, airline="Duffel Airways", dep="10:30"):
    return {"id": oid, "live_mode": False, "total_amount": amount, "total_currency": "GBP",
            "owner": {"name": airline}, "passengers": [{"id": "pas_1"}, {"id": "pas_2"}],
            "slices": [{"segments": [{"departing_at": f"{D}T{dep}:00", "arriving_at": f"{D}T12:05:00"}]}]}


class FakeResponse:
    def __init__(self, status, data=None, errors=None):
        self.status_code, self.ok = status, status < 400
        self._body = {"data": data} if errors is None else {"errors": errors}

    def json(self):
        return self._body


class FakeDuffel:
    """Answers like Duffel would. Change the attributes to simulate other situations."""

    def __init__(self):
        self.calls = []
        self.offers = [_offer("off_cheap", "120.00", dep="06:15"), _offer("off_mid", "150.00"),
                       _offer("off_live", "90.00") | {"live_mode": True}]
        self.current_amount = "150.00"     # what GET /air/offers/{id} returns now
        self.order_reply = FakeResponse(201, {"id": "ord_1", "booking_reference": "ZZ1234", "live_mode": False})
        self.stays_results = [
            {"id": "srr_1", "cheapest_rate_total_amount": "300.00", "cheapest_rate_currency": "GBP",
             "accommodation": {"name": "Duffel Test Hotel", "rating": 4}},
            {"id": "srr_2", "cheapest_rate_total_amount": "900.00", "cheapest_rate_currency": "GBP",
             "accommodation": {"name": "Pricey Test Hotel", "rating": 5}}]
        self.quote_amount = "300.00"

    def __call__(self, method, url, headers=None, params=None, json=None, timeout=None):
        path = url.replace(duffel.BASE_URL, "")
        self.calls.append({"method": method, "path": path, "headers": headers, "params": params, "body": json})
        if path == "/places/suggestions":
            code = {"pune": "PNQ", "panaji": "GOI"}.get(params["query"].lower(), "XXX")
            return FakeResponse(200, [{"type": "airport", "iata_code": code, "city_name": params["query"],
                                       "iata_country_code": "IN"}])
        if path == "/air/offer_requests":
            return FakeResponse(201, {"offers": self.offers})
        if path.startswith("/air/offers/"):
            if self.current_amount is None:
                return FakeResponse(404, errors=[{"message": "Offer no longer available"}])
            return FakeResponse(200, _offer(path.rsplit("/", 1)[1], self.current_amount))
        if path == "/air/orders":
            if isinstance(self.order_reply, Exception):
                raise self.order_reply
            return self.order_reply
        if path == "/stays/search":
            return FakeResponse(200, {"results": self.stays_results})
        if path.endswith("/actions/fetch_all_rates"):
            return FakeResponse(200, {"accommodation": {"rooms": [{"rates": [
                {"id": "rat_1", "total_amount": "300.00", "total_currency": "GBP"}]}]}})
        if path == "/stays/quotes":
            return FakeResponse(201, {"id": "quo_1", "total_amount": self.quote_amount, "total_currency": "GBP"})
        if path == "/stays/bookings":
            return FakeResponse(201, {"id": "bok_1", "reference": "HTL-REF", "live_mode": False})
        raise AssertionError(f"Unexpected Duffel call {method} {path}")

    def paths(self, method=None):
        return [c["path"] for c in self.calls if method in (None, c["method"])]


@pytest.fixture
def fake(monkeypatch, tmp_path):
    fake = FakeDuffel()
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", TOKEN)
    monkeypatch.setattr(duffel.requests, "request", fake)
    monkeypatch.setattr(duffel, "convert", lambda amount, f, t: round(amount * 100, 0))   # 1 GBP = 100 INR
    monkeypatch.setattr(booking, "AUDIT_LOG", tmp_path / "audit.log")
    duffel._IATA_CACHE.clear()
    offers.clear()
    booking._DRAFTS.clear()
    common.reset_call_counter()
    return fake


def _search():
    return flights.search_flights("Pune, India", "Panaji, India", D, 2, "INR")


# ------------------------------------------------------------------ provider choice and safety
def test_no_token_means_sample_data(monkeypatch):
    monkeypatch.setattr(requests, "request", lambda *a, **k: pytest.fail("no network expected"))
    assert config.flight_provider() == "mock" and config.hotel_provider() == "mock"
    assert "MOCK" in flights.search_flights("Pune", "Goa", D)["data_source"]


def test_live_tokens_are_refused(monkeypatch):
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "duffel_live_abc")
    assert config.duffel_status() == "refused_live" and config.flight_provider() == "mock"
    with pytest.raises(duffel.DuffelError):
        duffel.request("GET", "/air/offers/off_1")


def test_stays_needs_its_own_switch(fake, monkeypatch):
    assert config.flight_provider() == "duffel" and config.hotel_provider() == "mock"
    monkeypatch.setattr(config, "DUFFEL_STAYS_ENABLED", True)
    assert config.hotel_provider() == "duffel"


def test_token_is_sent_as_header_and_never_shown_in_errors(fake):
    fake.offers = []
    _search()
    assert fake.calls[0]["headers"]["Authorization"] == f"Bearer {TOKEN}"
    fake.order_reply = FakeResponse(422, errors=[{"message": "bad passenger"}])
    try:
        duffel.request("POST", "/air/orders", body={})
    except duffel.DuffelError as exc:
        assert TOKEN not in str(exc) and "bad passenger" in str(exc)


# ------------------------------------------------------------------ flight search
def test_search_maps_offers_and_skips_live_ones(fake):
    result = _search()
    ids = [o["id"] for o in result["options"]]
    assert ids == ["off_cheap", "off_mid"]                       # live offer dropped, cheapest first
    first = result["options"][0]
    assert first["origin_code"] == "PNQ" and first["destination_code"] == "GOI"
    assert first["departure_time"] == "06:15" and first["arrival_time"] == "12:05" and first["stops"] == 0
    assert first["total_price"] == 12000 and first["currency"] == "INR" and first["provider_currency"] == "GBP"
    assert "TEST MODE" in result["data_source"]


def test_search_request_shape(fake):
    _search()
    call = [c for c in fake.calls if c["path"] == "/air/offer_requests"][0]
    assert call["params"]["return_offers"] == "true"
    assert call["body"]["data"]["slices"] == [{"origin": "PNQ", "destination": "GOI", "departure_date": D}]
    assert len(call["body"]["data"]["passengers"]) == 2


def test_passenger_ids_are_kept_for_booking_but_not_shown_to_the_model(fake):
    option = _search()["options"][1]
    assert "passenger_ids" not in option
    assert offers.lookup(option["id"])["option"]["passenger_ids"] == ["pas_1", "pas_2"]


def test_past_dates_are_refused_before_calling_duffel(fake):
    with pytest.raises(common.ToolError):
        flights.search_flights("Pune", "Goa", (date.today() - timedelta(days=1)).isoformat())
    assert fake.calls == []


# ------------------------------------------------------------------ flight booking
def test_full_test_booking_sends_the_right_order(fake):
    draft = booking.create_draft(_search()["options"][1]["id"])
    assert draft.provider == "duffel" and draft.travellers_needed == 2
    record = booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert record["confirmation_code"] == "ZZ1234" and "Duffel test mode" in record["notice"]
    order = [c for c in fake.calls if c["path"] == "/air/orders"][0]["body"]["data"]
    assert order["selected_offers"] == ["off_mid"]
    assert order["payments"] == [{"type": "balance", "currency": "GBP", "amount": "150.00"}]
    assert [p["id"] for p in order["passengers"]] == ["pas_1", "pas_2"]
    assert order["passengers"][0]["email"] == "asha@example.com"


def test_price_is_rechecked_and_a_change_blocks_the_order(fake):
    draft = booking.create_draft(_search()["options"][1]["id"])
    fake.current_amount = "175.00"
    with pytest.raises(booking.PriceChangedError):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert "/air/orders" not in fake.paths() and draft.status == "price_changed"


def test_expired_offer_blocks_the_order(fake):
    draft = booking.create_draft(_search()["options"][1]["id"])
    fake.current_amount = None
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert draft.status == "unavailable" and "/air/orders" not in fake.paths()


@pytest.mark.parametrize("bad", [
    {"travellers": [ADULT]},                                            # one traveller missing
    {"phone_number": "98765 43210"},                                    # no country code
    {"travellers": [ADULT | {"born_on": "2015-01-01"}, ADULT2]},         # a child
    {"travellers": [ADULT | {"given_name": "A5ha"}, ADULT2]},            # digits in name
    {"travellers": [ADULT | {"title": "king"}, ADULT2]},                 # unknown title
])
def test_traveller_details_are_validated_before_anything_is_sent(fake, bad):
    draft = booking.create_draft(_search()["options"][1]["id"])
    before = len(fake.calls)
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, LEAD | bad, user_confirmed=True)
    assert len(fake.calls) == before and draft.status == "pending"


def test_lost_reply_is_not_retried_and_asks_to_check(fake):
    draft = booking.create_draft(_search()["options"][1]["id"])
    fake.order_reply = requests.Timeout()
    with pytest.raises(booking.BookingError, match="Do not try"):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert fake.paths("POST").count("/air/orders") == 1 and draft.status == "check_needed"
    with pytest.raises(booking.BookingError):                           # and it cannot be retried
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert fake.paths("POST").count("/air/orders") == 1


def test_duffel_refusal_leaves_nothing_booked(fake):
    draft = booking.create_draft(_search()["options"][1]["id"])
    fake.order_reply = FakeResponse(422, errors=[{"message": "Insufficient balance"}])
    with pytest.raises(booking.BookingError, match="nothing was booked"):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert draft.status == "pending"


def test_audit_log_has_no_personal_data(fake):
    draft = booking.create_draft(_search()["options"][1]["id"])
    booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    log = booking.AUDIT_LOG.read_text()
    assert "confirmed" in log
    for private in ("Asha", "Ravi", "example.com", "9876543210", "1995-04-12"):
        assert private not in log


def test_token_switched_to_live_after_drafting_still_cannot_book(fake, monkeypatch):
    draft = booking.create_draft(_search()["options"][1]["id"])
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "duffel_live_abc")
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert "/air/orders" not in fake.paths()


# ------------------------------------------------------------------ hotels (Stays)
@pytest.fixture
def stays(fake, monkeypatch):
    monkeypatch.setattr(config, "DUFFEL_STAYS_ENABLED", True)
    monkeypatch.setattr(hotels, "geocode_city", lambda city: (15.49, 73.82, "Panaji, Goa, India"))
    return fake


def test_stays_search_and_price_filter(stays):
    result = hotels.search_hotels("Panaji, Goa, India", D, 3, 2, max_price_per_night=15000)
    assert [o["id"] for o in result["options"]] == ["srr_1"]           # 90,000 INR / 3 nights is too much
    assert result["options"][0]["total_price"] == 30000 and "STAYS" in result["data_source"]


def test_stays_booking_uses_a_fresh_quote(stays):
    hotel_id = hotels.search_hotels("Panaji, Goa, India", D, 3, 2)["options"][0]["id"]
    draft = booking.create_draft(hotel_id)
    record = booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert record["confirmation_code"] == "HTL-REF"
    body = [c for c in stays.calls if c["path"] == "/stays/bookings"][0]["body"]["data"]
    assert body["quote_id"] == "quo_1" and len(body["guests"]) == 2
    assert "title" not in body["guests"][0]


def test_stays_quote_price_change_blocks_booking(stays):
    draft = booking.create_draft(hotels.search_hotels("Panaji, Goa, India", D, 3, 2)["options"][0]["id"])
    stays.quote_amount = "350.00"
    with pytest.raises(booking.PriceChangedError):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert "/stays/bookings" not in stays.paths()
