"""LiteAPI sandbox hotels, tested OFFLINE against a fake LiteAPI server."""
from datetime import date, timedelta

import pytest
import requests

from travelmate import booking, config, offers
from travelmate.tools import common, hotels, liteapi

D = (date.today() + timedelta(days=10)).isoformat()
KEY = "sand_fake-key-for-tests"
LEAD = {"name": "Asha Verma", "email": "asha@example.com", "phone_number": "+919876543210",
        "travellers": [{"given_name": "Asha", "family_name": "Verma"}]}


class FakeResponse:
    def __init__(self, status, body):
        self.status_code, self.ok, self._body = status, status < 400, body

    def json(self):
        return self._body


def _hotel(hid, *amounts):
    return {"hotelId": hid, "roomTypes": [
        {"offerId": f"off_{hid}_{i}", "offerRetailRate": {"amount": a, "currency": "INR"},
         "rates": [{"name": f"Room {i}"}]} for i, a in enumerate(amounts)]}


class FakeLiteApi:
    def __init__(self):
        self.calls = []
        self.search = {"data": [_hotel("lp1", 18000.0, 15000.0), _hotel("lp2", 60000.0), _hotel("lp3", 9000.0)],
                       "hotels": [{"id": "lp1", "name": "Sea View Inn", "starRating": 3},
                                  {"id": "lp2", "name": "Palace Resort", "starRating": 5}]}
        self.prebook = FakeResponse(200, {"data": {"prebookId": "pb_1", "price": 15000.0, "currency": "INR"}})
        self.book = FakeResponse(200, {"data": {"bookingId": "bk_1", "status": "CONFIRMED",
                                                "hotelConfirmationCode": "HC-777", "sandbox": True}})

    def __call__(self, method, url, headers=None, json=None, timeout=None):
        self.calls.append({"method": method, "url": url, "headers": headers, "body": json})
        if url.endswith("/hotels/rates"):
            return FakeResponse(200, self.search)
        if url.endswith("/rates/prebook"):
            return self.prebook
        if url.endswith("/rates/book"):
            if isinstance(self.book, Exception):
                raise self.book
            return self.book
        raise AssertionError(f"Unexpected LiteAPI call {method} {url}")

    def urls(self):
        return [c["url"].rsplit("/v3.0", 1)[1] for c in self.calls]


@pytest.fixture
def fake(monkeypatch, tmp_path):
    fake = FakeLiteApi()
    monkeypatch.setattr(config, "LITEAPI_KEY", KEY)
    monkeypatch.setattr(liteapi.requests, "request", fake)
    monkeypatch.setattr(hotels, "geocode_city", lambda city: (15.49, 73.82, "Panaji, Goa, India"))
    monkeypatch.setattr(booking, "AUDIT_LOG", tmp_path / "audit.log")
    offers.clear()
    booking._DRAFTS.clear()
    common.reset_call_counter()
    return fake


def _search(guests=2, **kw):
    return hotels.search_hotels("Panaji, Goa, India", D, 3, guests, currency="INR", **kw)


def _draft(guests=2):
    return booking.create_draft(_search(guests)["options"][1]["id"])     # Sea View Inn, 15,000


# ------------------------------------------------------------------ choosing the provider
def test_production_keys_are_refused(monkeypatch):
    monkeypatch.setattr(config, "LITEAPI_KEY", "prod_abc")
    assert config.liteapi_status() == "refused_live" and config.hotel_provider() == "mock"
    with pytest.raises(liteapi.LiteApiError):
        liteapi.request("POST", liteapi.SEARCH_URL, "/hotels/rates", body={})


def test_sandbox_key_turns_liteapi_on_but_duffel_stays_wins(fake, monkeypatch):
    assert config.hotel_provider() == "liteapi"
    monkeypatch.setattr(config, "DUFFEL_ACCESS_TOKEN", "duffel_test_x")
    monkeypatch.setattr(config, "DUFFEL_STAYS_ENABLED", True)
    assert config.hotel_provider() == "duffel"


# ------------------------------------------------------------------ search
def test_search_request_shape_and_key_header(fake):
    _search(guests=3)
    call = fake.calls[0]
    assert call["headers"]["X-API-Key"] == KEY
    body = call["body"]
    assert body["occupancies"] == [{"adults": 2}, {"adults": 1}] and body["currency"] == "INR"
    assert body["latitude"] == 15.49 and body["radius"] == 5000 and body["includeHotelData"] is True


def test_cheapest_offer_per_hotel_with_names(fake):
    options = _search()["options"]
    assert [o["id"] for o in options] == ["off_lp3_0", "off_lp1_1", "off_lp2_0"]   # cheapest first
    sea = options[1]
    assert sea["name"] == "Sea View Inn" and sea["stars"] == 3 and sea["room"] == "Room 1"
    assert sea["total_price"] == 15000 and sea["price_per_night_per_room"] == 5000
    assert options[0]["name"] == "Hotel lp3"                  # no hotel data: still readable


def test_nightly_price_filter(fake):
    assert [o["id"] for o in _search(max_price_per_night=6000)["options"]] == ["off_lp3_0", "off_lp1_1"]


def test_no_results_explains_itself(fake):
    fake.search = {"data": []}
    result = _search()
    assert result["options"] == [] and "No sandbox hotels" in result["note"]


# ------------------------------------------------------------------ booking
def test_full_sandbox_booking(fake):
    draft = _draft()
    assert draft.provider == "liteapi" and draft.travellers_needed == 1 and draft.traveller_fields == ()
    record = booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert record["confirmation_code"] == "HC-777" and "LiteAPI sandbox" in record["notice"]
    assert fake.calls[-2]["body"] == {"offerId": "off_lp1_1", "usePaymentSdk": False}
    body = fake.calls[-1]["body"]
    assert body["prebookId"] == "pb_1" and body["clientReference"] == draft.id
    assert body["payment"] == {"method": "ACC_CREDIT_CARD"}
    assert body["holder"] == {"firstName": "Asha", "lastName": "Verma", "email": "asha@example.com",
                              "phone": "+919876543210"}
    assert body["guests"][0]["occupancyNumber"] == 1


def test_one_guest_name_per_room(fake):
    draft = booking.create_draft(_search(guests=3)["options"][1]["id"])
    assert draft.travellers_needed == 2
    with pytest.raises(booking.BookingError, match="all 2"):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert not any(u.endswith("/rates/prebook") for u in fake.urls())


def test_prebook_price_change_blocks_booking(fake):
    draft = _draft()
    fake.prebook = FakeResponse(200, {"data": {"prebookId": "pb_1", "price": 16500.0, "currency": "INR"}})
    with pytest.raises(booking.PriceChangedError):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert "/rates/book" not in fake.urls() and draft.status == "price_changed"


def test_sold_out_blocks_booking(fake):
    draft = _draft()
    fake.prebook = FakeResponse(400, {"error": {"message": "rate no longer available"}})
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert draft.status == "unavailable" and "/rates/book" not in fake.urls()


def test_prebook_price_can_come_from_the_offer(fake):
    fake.prebook = FakeResponse(200, {"data": {"prebookId": "pb_9", "roomTypes": [
        {"offerRetailRate": {"amount": 15000.0, "currency": "INR"}}]}})
    draft = _draft()
    booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert fake.calls[-1]["body"]["prebookId"] == "pb_9"


def test_lost_reply_is_not_retried(fake):
    draft = _draft()
    fake.book = requests.Timeout()
    with pytest.raises(booking.BookingError, match="Do not try"):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert fake.urls().count("/rates/book") == 1 and draft.status == "check_needed"


def test_unconfirmed_status_is_not_reported_as_booked(fake):
    draft = _draft()
    fake.book = FakeResponse(200, {"data": {"bookingId": "bk_2", "status": "FAILED"}})
    with pytest.raises(booking.BookingError, match="nothing was booked"):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert draft.status != "confirmed"


def test_key_switched_to_production_after_drafting_cannot_book(fake, monkeypatch):
    draft = _draft()
    monkeypatch.setattr(config, "LITEAPI_KEY", "prod_abc")
    with pytest.raises(booking.BookingError):
        booking.confirm_booking(draft.id, LEAD, user_confirmed=True)
    assert "/rates/book" not in fake.urls()


def test_audit_log_has_no_personal_data(fake):
    booking.confirm_booking(_draft().id, LEAD, user_confirmed=True)
    log = booking.AUDIT_LOG.read_text()
    assert "confirmed" in log and "liteapi" in log
    for private in ("Asha", "example.com", "9876543210"):
        assert private not in log
