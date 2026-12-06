"""The new frontend helpers and demo mode (offline)."""
import json

from travelmate import booking, demo, offers, ui


def test_api_text_is_escaped_in_html():
    hotel = {"search_flights": [], "options": []}
    evil = "<script>alert(1)</script>"
    hotels = [{"options": [{"id": "h1", "name": evil, "stars": 4, "rooms": 1, "nights": 2,
                            "price_per_night_per_room": 100, "total_price": 200, "currency": "INR"}]}]
    budget = {"items": [{"label": "Hotel", "amount": 200}], "percent_of_budget_used": 10, "within_budget": True,
              "total_estimated": 2000, "budget": 20000, "remaining": 18000, "currency": "INR"}
    html = ui.overview([], hotels, budget)
    assert "<script>" not in html and "&lt;script&gt;" in html
    plan = {"days": [{"day": 1, "date": "2026-12-13", "items": [{"time": "10:00", "activity": evil, "place": evil}]}]}
    assert "<script>" not in ui.timeline(plan)


def test_overview_highlights_the_options_the_budget_used():
    flights = [{"options": [
        {"id": "a", "airline": "Early Air", "origin": "Pune", "destination": "Paris", "date": "d",
         "departure_time": "06:00", "stops": 0, "total_price": 100, "currency": "INR"},
        {"id": "b", "airline": "Late Air", "origin": "Pune", "destination": "Paris", "date": "d",
         "departure_time": "11:00", "stops": 0, "total_price": 150, "currency": "INR"}]}]
    budget = {"items": [{"label": "Outbound flights", "amount": 150}], "percent_of_budget_used": 5,
              "within_budget": True, "total_estimated": 500, "budget": 10000, "remaining": 9500, "currency": "INR"}
    html = ui.overview(flights, [], budget)
    assert "Late Air" in html and "Early Air" not in html


def test_hero_cycles_destinations_and_never_breaks_without_photos():
    first, second = ui.hero(0, "sample", "sample"), ui.hero(1, "sample", "sample")
    assert "Paris" in first and ">01<" in first and ">02<" in second
    assert "TRAVEL FAR" in ui.styles() or "TRAVEL FAR" in first


def test_bundled_demo_trip_loads_and_sample_options_can_be_drafted(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "SAVED", tmp_path / "none.json")
    monkeypatch.setattr(booking, "AUDIT_LOG", tmp_path / "audit.log")
    offers.clear()
    trip = demo.load()
    assert trip and trip["stopped"] == "finished" and "demo trip" in trip["answer"]
    option = trip["data"]["search_flights"][0]["options"][1]
    assert booking.create_draft(option["id"]).status == "pending"


def test_saved_demo_trip_wins_over_the_bundled_one(tmp_path, monkeypatch):
    monkeypatch.setattr(demo, "DEMO_DIR", tmp_path)
    monkeypatch.setattr(demo, "SAVED", tmp_path / "my_demo_trip.json")
    demo.save({"answer": "my trip", "data": {}, "tool_log": [("search_flights", True)], "stopped": "finished",
               "extra": "ignored"})
    trip = demo.load()
    assert trip["answer"] == "my trip" and "extra" not in json.loads((tmp_path / "my_demo_trip.json").read_text())
