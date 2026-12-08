"""The plan always covers the return flight, and the budget card shows where the money goes."""
from types import SimpleNamespace

from travelmate import agent as agent_module, ui
from travelmate.agent import Agent
from travelmate.toolkit import build_tools, trip_completion_check


def call(name, ok=True, **args):
    return {"name": name, "ok": ok, "args": args, "result": {}}


OUT = call("search_flights", origin="Mumbai, India", destination="Tokyo, Japan", date_="2026-12-15")
BACK = call("search_flights", origin="Tokyo", destination="Mumbai", date_="2026-12-17")


def test_no_flights_means_nothing_to_check():
    assert trip_completion_check([call("get_weather")]) is None


def test_missing_return_flight_is_caught():
    assert "RETURN flight" in trip_completion_check([OUT, call("calculate_budget", flight_outbound_total=1)])


def test_budget_without_the_return_price_is_caught():
    msg = trip_completion_check([OUT, BACK, call("calculate_budget", flight_outbound_total=1)])
    assert "flight_return_total" in msg


def test_complete_plan_passes_even_with_different_city_spelling():
    assert trip_completion_check([OUT, BACK, call("calculate_budget", flight_outbound_total=1,
                                                   flight_return_total=2)]) is None


def test_agent_is_sent_back_once_for_the_return_flight(monkeypatch):
    def tool_call(i, name, args):
        import json
        return SimpleNamespace(id=f"c{i}", function=SimpleNamespace(name=name, arguments=json.dumps(args)))
    replies = [
        SimpleNamespace(content="", tool_calls=[tool_call(1, "search_flights",
                        {"origin": "Mumbai, India", "destination": "Tokyo, Japan", "date_": "2026-12-15"})]),
        SimpleNamespace(content="Here is your plan (outbound only)", tool_calls=None),      # too early
        SimpleNamespace(content="", tool_calls=[tool_call(2, "search_flights",
                        {"origin": "Tokyo, Japan", "destination": "Mumbai, India", "date_": "2026-12-17"})]),
        SimpleNamespace(content="", tool_calls=[tool_call(3, "calculate_budget",
                        {"travellers": 2, "days": 3, "currency": "INR", "budget_amount": 200000,
                         "flight_outbound_total": 30000, "flight_return_total": 28000})]),
        SimpleNamespace(content="Full plan with return", tool_calls=None),
    ]
    sent = []
    monkeypatch.setattr(agent_module, "chat", lambda messages, **kw: (sent.append(list(messages)), replies.pop(0))[1])
    result = Agent(build_tools(), verbose=False, completion_check=trip_completion_check).run("plan Tokyo")
    assert result.answer == "Full plan with return" and result.stopped_reason == "finished"
    assert any("RETURN flight" in (m.get("content") or "") for m in sent[2])
    assert [c["name"] for c in result.tool_calls] == ["search_flights", "search_flights", "calculate_budget"]


BUDGET = {"items": [{"label": "Outbound flights", "amount": 30000}, {"label": "Return flights", "amount": 28000},
                    {"label": "Hotel", "amount": 20000}], "percent_of_budget_used": 50, "within_budget": True,
          "total_estimated": 100000, "budget": 200000, "remaining": 100000, "currency": "INR"}


def test_budget_card_shows_flights_both_ways_hotel_and_the_rest():
    html = ui.overview([], [], BUDGET)
    assert "Flights (both ways)" in html and "INR 58,000" in html
    assert "INR 20,000" in html and "INR 22,000" in html          # 100,000 - 58,000 - 20,000


def test_an_estimated_return_flight_is_labelled():
    html = ui.overview([], [], BUDGET)
    assert "Return · estimate" in html and "INR 28,000" in html
