"""Requests to the model stay small enough for Groq's free tier, while the app keeps full results."""
import json
from types import SimpleNamespace

from travelmate import agent as agent_module
from travelmate import config
from travelmate.agent import Agent, estimate_tokens
from travelmate.toolkit import TRAVEL_SYSTEM_PROMPT, build_tools

FLIGHT = {"id": "off_1", "airline": "Duffel Airways", "origin": "Pune, India", "destination": "Paris, France",
          "origin_code": "PNQ", "destination_code": "CDG", "date": "2026-12-13", "departure_time": "10:30",
          "arrival_time": "18:05", "stops": 1, "price_per_person": 30000, "total_price": 60000,
          "currency": "INR", "provider": "duffel", "provider_total": 600.0, "provider_total_text": "600.00",
          "provider_currency": "GBP"}
FLIGHTS = {"data_source": "DUFFEL TEST MODE - real API, but test airlines", "travellers": 2,
           "options": [dict(FLIGHT, id=f"off_{i}") for i in range(5)], "note": "One-way test-mode fares."}


def _tool(name):
    return next(t for t in build_tools() if t.name == name)


def test_compact_flight_view_drops_provider_details():
    shown = _tool("search_flights").for_model(FLIGHTS)
    assert shown["source"] == "DUFFEL TEST MODE" and shown["route"] == "Pune, India to Paris, France"
    option = shown["options"][0]
    assert option["id"] == "off_0" and option["total_price"] == 60000 and option["departs"] == "10:30"
    assert not any(k.startswith("provider") for k in option)
    assert len(json.dumps(shown)) < len(json.dumps(FLIGHTS)) * 0.6


def test_app_still_gets_the_full_result(monkeypatch):
    calls = [SimpleNamespace(id="c1", function=SimpleNamespace(
        name="search_flights", arguments=json.dumps({"origin": "Pune", "destination": "Paris", "date_": "2026-12-13"})))]
    replies = [SimpleNamespace(content="", tool_calls=calls), SimpleNamespace(content="done", tool_calls=None)]
    sent = []
    monkeypatch.setattr(agent_module, "chat", lambda messages, tools=None, **kw: (sent.append(json.dumps(messages)),
                                                                                 replies.pop(0))[1])
    tools = build_tools()
    next(t for t in tools if t.name == "search_flights").func = lambda **kw: FLIGHTS
    result = Agent(tools, verbose=False).run("flights please")
    assert result.tool_calls[0]["result"] == FLIGHTS                  # full data for the app's tables
    assert "provider_total" not in sent[-1] and "off_4" in sent[-1]    # compact data for the model


def test_replies_use_the_configured_token_allowance(monkeypatch):
    seen = {}
    monkeypatch.setattr(agent_module, "chat",
                        lambda messages, tools=None, **kw: (seen.update(kw), SimpleNamespace(content="hi", tool_calls=None))[1])
    Agent(build_tools(), verbose=False).run("hello")
    assert seen["max_tokens"] == config.MAX_REPLY_TOKENS <= 2500


def test_old_tool_results_are_shortened_only_when_needed(monkeypatch):
    monkeypatch.setattr(config, "MAX_REQUEST_TOKENS", 3000)
    monkeypatch.setattr(config, "MAX_REPLY_TOKENS", 1000)
    big = json.dumps({"rows": ["x" * 80] * 60})                       # ~1,400 tokens each
    messages = [{"role": "system", "content": "rules"}] + [
        {"role": "tool", "tool_call_id": str(i), "content": big} for i in range(5)]
    agent_module._fit_token_budget(messages, [])
    tools = [m["content"] for m in messages if m["role"] == "tool"]
    assert all("shortened" in t for t in tools[:2])                    # oldest two shortened
    assert tools[2:] == [big, big, big]                                # newest three untouched

    small = [{"role": "tool", "tool_call_id": "1", "content": "short"}] * 5
    agent_module._fit_token_budget(small, [])
    assert all(m["content"] == "short" for m in small)


def test_a_typical_full_trip_fits_the_free_tier():
    """System prompt + tools + two flight searches, hotels, itinerary and budget, compacted."""
    hotel = {"id": "off_h", "name": "Hotel Lumiere Paris Centre", "stars": 4, "room": "Double room",
             "price_per_night_per_room": 9000, "rooms": 1, "nights": 3, "total_price": 27000, "currency": "INR",
             "provider": "liteapi", "provider_total": 27000, "provider_currency": "INR"}
    hotels = {"data_source": "LITEAPI SANDBOX - real hotels", "city": "Paris, France", "check_in": "2026-12-13",
              "options": [dict(hotel, id=f"h{i}") for i in range(5)], "note": "Cheapest room per hotel."}
    items = [{"time": "10:00", "activity": "Visit", "place": "Musee de l'Orangerie",
              "address": "Jardin des Tuileries, Place de la Concorde, 75001 Paris, France"}] * 4
    itinerary = {"data_source": "Real places", "city": "Paris, France", "notes": ["Opening hours not checked."],
                 "days": [{"day": d, "date": "2026-12-13", "weather_note": "Light rain", "items": items}
                          for d in range(1, 4)]}
    budget = {"currency": "INR", "budget": 1200000, "total_estimated": 200000, "remaining": 1000000,
              "items": [{"label": f"Item {i}", "amount": 1000, "kind": "estimate"} for i in range(8)],
              "notes": ["Within budget."]}
    tools = build_tools()
    view = {t.name: (t.for_model or (lambda r: r)) for t in tools}
    results = [("search_flights", FLIGHTS), ("search_flights", FLIGHTS), ("search_hotels", hotels),
               ("create_itinerary", itinerary), ("calculate_budget", budget)]
    messages = [{"role": "system", "content": TRAVEL_SYSTEM_PROMPT},
                {"role": "user", "content": "Plan a 3-day trip from Pune to Paris for 2, budget 1,200,000 INR."}]
    for n, (name, result) in enumerate(results):
        messages.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": str(n), "type": "function", "function": {"name": name, "arguments": "{}"}}]})
        messages.append({"role": "tool", "tool_call_id": str(n),
                         "content": json.dumps(view[name](result), separators=(",", ":"))})
    total = estimate_tokens(messages, [t.schema() for t in tools]) + config.MAX_REPLY_TOKENS
    assert total < 8000, total


# ------------------------------------------------------------------ short labels and the 413 retry
from travelmate import booking, llm, offers  # noqa: E402

LONG_ID = "GE5ESNBSGI2TAMRQGI3DMLBSGAZDMLJRGIWTCN" * 12          # LiteAPI offer ids are this long


def test_the_model_sees_short_labels_and_bookings_still_use_the_real_id(tmp_path, monkeypatch):
    monkeypatch.setattr(booking, "AUDIT_LOG", tmp_path / "audit.log")
    offers.clear()
    hotel = {"id": LONG_ID, "name": "Sea View Inn", "stars": 3, "price_per_night_per_room": 5000, "rooms": 1,
             "nights": 2, "total_price": 10000, "currency": "INR", "provider": "liteapi",
             "provider_total": 10000, "provider_currency": "INR"}
    offers.register("hotel", [hotel], {"city": "Goa"})
    shown = _tool("search_hotels").for_model({"data_source": "LITEAPI SANDBOX - x", "options": [hotel]})
    assert shown["options"][0]["id"] == "H1" and LONG_ID not in json.dumps(shown)
    draft_id = booking.prepare_booking("h1")["draft_id"]          # what the AI sends (any case)
    assert booking.get_draft(draft_id).offer_id == LONG_ID       # the provider still gets the real id
    assert booking.create_draft(LONG_ID).id == draft_id          # same option = same draft, either way


def test_a_too_large_request_is_shrunk_and_retried_once(monkeypatch):
    calls = []

    def fake_chat(messages, tools=None, max_tokens=None, **kw):
        calls.append((max_tokens, [m["content"] for m in messages if m.get("role") == "tool"]))
        if len(calls) == 2:
            raise llm.RequestTooLargeError("too large")
        if len(calls) == 1:
            ids = [SimpleNamespace(id=f"c{i}", function=SimpleNamespace(name="calculate_budget", arguments="{}"))
                   for i in range(2)]
            return SimpleNamespace(content="", tool_calls=ids)
        return SimpleNamespace(content="done", tool_calls=None)
    monkeypatch.setattr(agent_module, "chat", fake_chat)
    tools = build_tools()
    next(t for t in tools if t.name == "calculate_budget").func = lambda **kw: {"rows": ["x" * 80] * 40}
    result = Agent(tools, verbose=False).run("plan")
    assert result.answer == "done" and calls[-1][0] == 1500                # retried with a shorter reply
    assert all("shortened" in c for c in calls[-1][1][:-1])                # older results cut hard
    assert "shortened" not in calls[-1][1][-1]                             # the newest kept whole


def test_a_second_refusal_reaches_the_user(monkeypatch):
    def always_too_big(messages, **kw):
        raise llm.RequestTooLargeError("too large")
    monkeypatch.setattr(agent_module, "chat", always_too_big)
    import pytest
    with pytest.raises(llm.RequestTooLargeError):
        Agent(build_tools(), verbose=False).run("plan")


def test_a_live_trip_with_long_provider_ids_still_fits():
    offers.clear()
    hotel = {"name": "Hotel Lumiere Paris Centre", "stars": 4, "price_per_night_per_room": 9000, "rooms": 1,
             "nights": 3, "total_price": 27000, "currency": "INR", "provider": "liteapi"}
    hotel_options = [dict(hotel, id=LONG_ID + str(i)) for i in range(5)]
    offers.register("hotel", hotel_options, {})
    flights_out = dict(FLIGHTS, options=[dict(FLIGHT, id=f"off_0000AbCdEfGhIjKlMnOpQr{i}") for i in range(5)])
    offers.register("flight", flights_out["options"], {})
    view = {t.name: (t.for_model or (lambda r: r)) for t in build_tools()}
    results = [("search_flights", flights_out), ("search_flights", flights_out),
               ("search_hotels", {"data_source": "LITEAPI SANDBOX - x", "city": "Paris", "options": hotel_options})]
    messages = [{"role": "system", "content": TRAVEL_SYSTEM_PROMPT}, {"role": "user", "content": "Plan Paris"}]
    for n, (name, r) in enumerate(results):
        messages.append({"role": "assistant", "content": "", "tool_calls": [
            {"id": str(n), "type": "function", "function": {"name": name, "arguments": "{}"}}]})
        messages.append({"role": "tool", "tool_call_id": str(n),
                         "content": json.dumps(view[name](r), separators=(",", ":"))})
    assert LONG_ID not in json.dumps(messages)
    assert estimate_tokens(messages, [t.schema() for t in build_tools()]) + config.MAX_REPLY_TOKENS < 8000
