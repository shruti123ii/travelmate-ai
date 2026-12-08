"""Links to real booking websites: correct format, safely encoded, and never a broken or unsafe link."""
from urllib.parse import parse_qs, urlparse

from travelmate import links, ui

DUFFEL = {"origin": "Pune, India", "destination": "Paris, France", "origin_code": "PNQ", "destination_code": "CDG",
          "date": "2026-12-20", "airline": "Duffel Airways", "departure_time": "10:30", "stops": 0,
          "total_price": 60000, "currency": "INR"}
SAMPLE = {k: v for k, v in DUFFEL.items() if not k.endswith("_code")}


def test_skyscanner_uses_airport_codes_date_and_travellers():
    url = links.skyscanner_flight(DUFFEL, 2)
    assert url == "https://www.skyscanner.co.in/transport/flights/pnq/cdg/261220/?adultsv2=2"


def test_sample_flights_use_the_main_airport_of_known_cities():
    assert links.skyscanner_flight(SAMPLE, 2) == "https://www.skyscanner.co.in/transport/flights/pnq/cdg/261220/?adultsv2=2"
    unknown = dict(SAMPLE, origin="Atlantis, Ocean")
    assert links.skyscanner_flight(unknown, 2) is None                    # no guessing: no link at all


def test_real_hotel_searched_by_name_sample_hotel_by_city():
    real = {"name": "Hotel Lumière & Spa", "rooms": 1, "nights": 2, "provider": "liteapi"}
    params = parse_qs(urlparse(links.booking_hotel(real, "Paris, France", "2026-12-20", 2)).query)
    assert params["ss"] == ["Hotel Lumière & Spa, Paris"]                 # '&' safely encoded, not a new parameter
    assert params["checkin"] == ["2026-12-20"] and params["checkout"] == ["2026-12-22"]
    assert params["group_adults"] == ["2"] and params["no_rooms"] == ["1"]
    sample = dict(real, provider="mock", name="Sample Sea View Inn")
    assert parse_qs(urlparse(links.booking_hotel(sample, "Paris, France", "2026-12-20", 2)).query)["ss"] == ["Paris, France"]


def test_missing_data_gives_no_link_instead_of_a_broken_one():
    assert links.skyscanner_flight({"origin": "Pune"}) is None
    assert links.booking_hotel({"rooms": 1}, "", "2026-12-20") is None


def test_trip_cards_link_safely_in_a_new_tab():
    budget = {"items": [{"label": "Outbound flights", "amount": 60000}], "percent_of_budget_used": 50,
              "within_budget": True, "total_estimated": 60000, "budget": 120000, "remaining": 60000, "currency": "INR"}
    html = ui.overview([{"travellers": 2, "options": [DUFFEL]}], [], budget)
    assert "skyscanner.co.in/transport/flights/pnq/cdg/261220/?adultsv2=2" in html
    assert "target='_blank' rel='noopener noreferrer'" in html
    evil = dict(SAMPLE, origin="Pune' onmouseover='alert(1)")
    html = ui.overview([{"travellers": 1, "options": [evil]}], [], budget)
    assert "onmouseover='" not in html                                    # quotes in data can't escape the link


def test_a_bad_date_gives_no_link():
    assert links.skyscanner_flight(dict(DUFFEL, date="soon")) is None
    assert links.booking_hotel({"rooms": 1}, "Paris", "next week") is None
