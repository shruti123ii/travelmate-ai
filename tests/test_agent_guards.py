import json
from itertools import count
from types import SimpleNamespace

from travelmate import agent as agent_module
from travelmate.agent import Agent, ToolSpec


def call(name, args, call_id="c1"):
    return SimpleNamespace(id=call_id, function=SimpleNamespace(name=name, arguments=json.dumps(args)))


def reply(content="", calls=None):
    return SimpleNamespace(content=content, tool_calls=calls or None)


def use_fake_model(monkeypatch, replies=None, make=None):
    """Replace the real model with scripted replies (a list) or a function (make)."""
    queue = list(replies or [])
    monkeypatch.setattr(agent_module, "chat",
                        lambda messages, tools=None, **kw: make() if make else queue.pop(0))


def boom(**kwargs):
    raise ValueError("tool exploded")


TOOLS = [
    ToolSpec("echo", "Echo a number", {"type": "object", "properties": {"x": {"type": "integer"}}}, lambda x: {"x": x}),
    ToolSpec("optional", "Has an optional input", {"type": "object", "properties": {}}, lambda a, b=5: {"b": b}),
    ToolSpec("boom", "Always fails", {"type": "object", "properties": {}}, boom),
]


def make_agent(**kw):
    return Agent(TOOLS, verbose=False, **kw)


def test_plain_answer_finishes(monkeypatch):
    use_fake_model(monkeypatch, [reply("Hello")])
    r = make_agent().run("hi")
    assert r.answer == "Hello" and r.stopped_reason == "finished" and r.tool_calls == []


def test_tool_is_run_and_result_recorded(monkeypatch):
    use_fake_model(monkeypatch, [reply(calls=[call("echo", {"x": 1})]), reply("Done")])
    r = make_agent().run("go")
    assert r.answer == "Done" and r.tool_calls[0]["ok"] and r.tool_calls[0]["result"] == {"x": 1}


def test_step_limit_stops_a_runaway_agent(monkeypatch):
    counter = count()
    use_fake_model(monkeypatch, make=lambda: reply(calls=[call("echo", {"x": next(counter)}, "id")]))
    r = make_agent(max_steps=3).run("go")
    assert r.stopped_reason == "step_limit" and r.steps == 3


def test_tool_call_limit_stops_the_agent(monkeypatch):
    three = [call("echo", {"x": i}, f"id{i}") for i in range(3)]
    use_fake_model(monkeypatch, make=lambda: reply(calls=three))
    r = make_agent(max_tool_calls=2).run("go")
    assert r.stopped_reason == "tool_limit" and len(r.tool_calls) == 2


def test_repeated_identical_call_is_blocked(monkeypatch):
    use_fake_model(monkeypatch, [reply(calls=[call("echo", {"x": 1}, "a")]),
                                 reply(calls=[call("echo", {"x": 1}, "b")]), reply("ok")])
    r = make_agent().run("go")
    assert [c["ok"] for c in r.tool_calls] == [True, False]


def test_null_arguments_are_dropped(monkeypatch):
    use_fake_model(monkeypatch, [reply(calls=[call("optional", {"a": 1, "b": None})]), reply("ok")])
    r = make_agent().run("go")
    assert r.tool_calls[0]["ok"] and r.tool_calls[0]["result"] == {"b": 5}


def test_unknown_and_failing_tools_do_not_crash(monkeypatch):
    use_fake_model(monkeypatch, [reply(calls=[call("nope", {}, "a")]),
                                 reply(calls=[call("boom", {}, "b")]), reply("Sorry, a tool failed.")])
    r = make_agent().run("go")
    assert [c["ok"] for c in r.tool_calls] == [False, False] and r.stopped_reason == "finished"


def test_silent_model_is_nudged_to_continue(monkeypatch):
    use_fake_model(monkeypatch, [reply(""), reply("Final answer")])
    assert make_agent().run("go").answer == "Final answer"