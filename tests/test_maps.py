"""Google Maps links and the itinerary map. No network and no API key are needed."""
from urllib.parse import parse_qs, urlparse

from travelmate import links, ui
from travelmate.itinerary import build_itinerary
from travelmate.toolkit import _itinerary_for_model

EIFFEL = {"time": "16:00", "activity": "Visit", "place": "Eiffel Tower",
          "address": "Champ de Mars, 75007 Paris", "lat": 48.8584, "lon": 2.2945}
LOUVRE = {"time": "10:30", "activity": "Visit", "place": "Louvre Museum",
          "address": "Rue de Rivoli, 75001 Paris", "lat": 48.8606, "lon": 2.3376}
CAFE = {"time": "13:00", "activity": "Lunch", "place": "Cafe & Co", "address": None}
FREE = {"time": "14:00", "activity": "Arrive and check in", "place": None, "address": None}


def _query(url):
    return {k: v[0] for k, v in parse_qs(urlparse(url).query).items()}


def test_place_link_uses_name_and_address():
    url = links.google_maps_place(EIFFEL, "Paris, France")
    assert url.startswith("https://www.google.com/maps/search/?")
    assert _query(url) == {"api": "1", "query": "Eiffel Tower, Champ de Mars, 75007 Paris"}


def test_place_without_address_uses_city_and_is_encoded():
    q = _query(links.google_maps_place(CAFE, "Paris, Ile-de-France, France"))
    assert q["query"] == "Cafe & Co, Paris"          # '&' is encoded, so it can't break the link


def test_no_link_for_a_stop_without_a_place():
    assert links.google_maps_place(FREE, "Paris") is None


def test_day_route_goes_through_stops_in_order():
    q = _query(links.google_maps_day_route([FREE, LOUVRE, CAFE, EIFFEL], "Paris"))
    assert q["origin"].startswith("Louvre Museum")
    assert q["waypoints"] == "Cafe & Co, Paris"
    assert q["destination"].startswith("Eiffel Tower")


def test_day_route_needs_two_places_and_caps_waypoints():
    assert links.google_maps_day_route([FREE, EIFFEL], "Paris") is None
    many = [{"place": f"Stop {n}", "address": f"{n} Rue X"} for n in range(8)]
    q = _query(links.google_maps_day_route(many, "Paris"))
    assert len(q["waypoints"].split("|")) == links.MAX_WAYPOINTS


def test_map_points_skip_stops_without_valid_coordinates():
    plan = {"days": [{"day": 1, "items": [FREE, EIFFEL, {"place": "X", "lat": "bad", "lon": 1},
                                          {"place": "Y", "lat": 120, "lon": 1}]},
                     {"day": 2, "items": [LOUVRE]}]}
    points = links.map_points(plan)
    assert [(p["day"], p["place"]) for p in points] == [(1, "Eiffel Tower"), (2, "Louvre Museum")]


def test_itinerary_keeps_coordinates_but_the_ai_never_sees_them():
    plan = build_itinerary("2026-12-13", 2, [EIFFEL | {"name": "Eiffel Tower"}],
                           [LOUVRE | {"name": "Louvre Museum"}])
    visits = [i for d in plan for i in d["items"] if i["place"] == "Eiffel Tower"]
    assert visits and visits[0]["lat"] == 48.8584
    for_ai = str(_itinerary_for_model({"city": "Paris", "days": plan}))
    assert "48.8584" not in for_ai and "Champ de Mars" not in for_ai


def test_timeline_shows_map_and_route_links():
    html = ui.timeline({"city": "Paris", "days": [{"day": 1, "date": "2026-12-13",
                                                   "items": [FREE, EIFFEL, LOUVRE]}]})
    assert html.count("google.com/maps/search") == 2
    assert "google.com/maps/dir" in html and "Day route in Google Maps" in html
    assert "target='_blank'" in html


def test_day_colours_cycle():
    assert ui.day_colour(1) != ui.day_colour(2)
    assert ui.day_colour(1) == ui.day_colour(1 + len(ui.DAY_COLOURS))


# ------------------------------------------------------------------ curved destination row in the hero
def test_arc_is_centred_and_never_wider_than_the_limit():
    assert ui.arc_offsets(6) == [-2, -1, 0, 1, 2]
    assert ui.arc_offsets(7) == [-3, -2, -1, 0, 1, 2, 3]
    assert ui.arc_offsets(13) == list(range(-5, 6))
    assert ui.arc_offsets(30) == list(range(-5, 6))
    assert ui.arc_offsets(1) == [0]


def test_hero_puts_the_selected_destination_in_the_middle():
    html = ui.hero(2, "sample", "sample")
    cards = html.split("class='tm-card ")[1:]
    middle = cards[len(cards) // 2]
    assert middle.startswith("tm-active") and ui.DESTINATIONS[2]["name"] in middle
    assert "rotateY(0deg)" in middle
    assert f"rotateY({ui.RING_STEP * (len(cards) // 2)}deg)" in cards[0]      # left edge turns inward
