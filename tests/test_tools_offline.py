from datetime import date, timedelta

import pytest

from travelmate.tools import flights, hotels, weather
from travelmate.tools.common import ToolError

D = (date.today() + timedelta(days=5)).isoformat()


def test_flights_are_labelled_mock_and_repeatable():
    a = flights.search_flights("Pune", "Goa", D, 2, "INR")
    assert "MOCK" in a["data_source"]
    assert a == flights.search_flights("Pune", "Goa", D, 2, "INR")


def test_flight_total_is_price_times_travellers():
    for o in flights.search_flights("Pune", "Goa", D, 3, "INR")["options"]:
        assert o["total_price"] == pytest.approx(o["price_per_person"] * 3)


def test_other_currencies_are_scaled():
    inr = flights.search_flights("Pune", "Goa", D, 1, "INR")["options"][0]["price_per_person"]
    usd = flights.search_flights("Pune", "Goa", D, 1, "USD")["options"][0]["price_per_person"]
    assert usd < inr


def test_flight_bad_inputs_are_rejected():
    with pytest.raises(ToolError):
        flights.search_flights("Pune", "Goa", "not-a-date")
    with pytest.raises(ToolError):
        flights.search_flights("Pune", "Goa", D, 1, "XYZ")


def test_hotel_price_filter_and_name():
    result = hotels.search_hotels("Panaji, Goa, India", D, 3, 2, max_price_per_night=5000)
    assert all(o["price_per_night_per_room"] <= 5000 for o in result["options"])
    assert all("India" not in o["name"] for o in result["options"])


def test_hotel_with_impossible_price_explains_itself():
    result = hotels.search_hotels("Goa", D, 3, 2, max_price_per_night=10)
    assert result["options"] == [] and "No sample hotels" in result["note"]


def test_weather_rejects_bad_dates_without_network():
    with pytest.raises(ToolError):
        weather.get_weather("Goa", "yesterday", "today")
    with pytest.raises(ToolError):
        weather.get_weather("Goa", D, (date.today() + timedelta(days=1)).isoformat())  # end before start
    with pytest.raises(ToolError):
        weather.get_weather("Goa", "2020-01-01", "2020-01-03")                         # in the past


def test_weather_beyond_forecast_window_gives_note_not_fake_data():
    far = date.today() + timedelta(days=60)
    result = weather.get_weather("Goa", far.isoformat(), (far + timedelta(days=2)).isoformat())
    assert result["days"] == [] and "note" in result