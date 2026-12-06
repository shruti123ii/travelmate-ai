from datetime import date, timedelta

from travelmate.itinerary import build_itinerary

START = (date.today() + timedelta(days=5)).isoformat()
SIGHTS = [{"name": f"Sight {i}", "address": f"A{i}"} for i in range(1, 9)]
FOOD = [{"name": f"Cafe {i}", "address": f"S{i}"} for i in range(1, 7)]


def places_in(plan):
    return [i["place"] for d in plan for i in d["items"] if i["place"]]


def test_no_place_is_repeated_and_all_come_from_inputs():
    names = places_in(build_itinerary(START, 4, SIGHTS, FOOD))
    assert len(names) == len(set(names))
    assert set(names) <= {p["name"] for p in SIGHTS + FOOD}


def test_arrival_day_is_light():
    plan = build_itinerary(START, 3, SIGHTS, FOOD)
    assert plan[0]["items"][0]["activity"].startswith("Arrive") and len(plan[0]["items"]) == 3


def test_late_start_when_user_dislikes_early_mornings():
    plan = build_itinerary(START, 3, SIGHTS, FOOD, preferences=["hate early mornings"])
    assert plan[1]["items"][0]["time"] == "10:30"


def test_rainy_day_prefers_indoor_places():
    day2 = (date.fromisoformat(START) + timedelta(days=1)).isoformat()
    plan = build_itinerary(START, 3, SIGHTS, FOOD, [{"name": "Museum A", "address": "M"}],
                           [{"date": day2, "rain_chance_percent": 90}])
    assert plan[1]["items"][0]["place"] == "Museum A"


def test_runs_out_of_places_without_inventing_any():
    plan = build_itinerary(START, 3, SIGHTS[:1], FOOD[:1])
    assert set(places_in(plan)) <= {"Sight 1", "Cafe 1"}
    assert any("Free time" in i["activity"] for d in plan for i in d["items"])


def test_morning_flight_leaves_no_activities_on_last_day():
    last = build_itinerary(START, 3, SIGHTS, FOOD, return_departure_time="10:30")[-1]
    assert len(last["items"]) == 1
    assert last["items"][0]["activity"].startswith("Check out")
    assert last["items"][0]["time"] == "07:30"


def test_evening_flight_keeps_early_activities_only():
    last = build_itinerary(START, 3, SIGHTS, FOOD, return_departure_time="20:00")[-1]
    times = [i["time"] for i in last["items"]]
    assert "09:30" in times and "15:30" not in times


def test_without_flight_time_last_day_is_unchanged():
    last = build_itinerary(START, 3, SIGHTS, FOOD)[-1]
    assert last["items"][-1]["activity"] == "Check out and head home"