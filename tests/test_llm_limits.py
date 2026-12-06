"""Groq rate limits: wait and retry when asked, but never forever. Offline (Groq is faked)."""
from types import SimpleNamespace

import groq
import httpx
import pytest

from travelmate import llm


def _rate_limit(retry_after=None):
    headers = {"retry-after": str(retry_after)} if retry_after is not None else {}
    response = httpx.Response(429, headers=headers, request=httpx.Request("POST", "https://api.groq.com"))
    return groq.RateLimitError("rate limit", response=response, body=None)


class FakeClient:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

    def create(self, **request):
        self.calls += 1
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return SimpleNamespace(choices=[SimpleNamespace(message=outcome)])


@pytest.fixture
def fake(monkeypatch):
    slept, waits = [], []
    monkeypatch.setattr(llm, "_sleep", slept.append)
    monkeypatch.setattr(llm, "on_wait", waits.append)

    def install(*outcomes):
        client = FakeClient(outcomes)
        monkeypatch.setattr(llm, "get_client", lambda: client)
        return client
    return SimpleNamespace(install=install, slept=slept, waits=waits)


def test_waits_as_asked_then_succeeds(fake):
    client = fake.install(_rate_limit(12), "hello")
    assert llm.chat([{"role": "user", "content": "hi"}]) == "hello"
    assert client.calls == 2 and fake.slept == [13] and fake.waits == [13]


def test_uses_a_default_wait_without_a_header(fake):
    fake.install(_rate_limit(), "ok")
    llm.chat([])
    assert fake.slept == [llm.DEFAULT_WAIT + 1]


def test_gives_up_after_the_total_wait_budget(fake):
    client = fake.install(*[_rate_limit(30)] * 10)
    with pytest.raises(llm.LLMError, match="still reached"):
        llm.chat([])
    assert sum(fake.slept) <= llm.MAX_RATE_LIMIT_WAIT and client.calls < 10


def test_daily_limit_does_not_wait_at_all(fake):
    fake.install(_rate_limit(3600))
    with pytest.raises(llm.LLMError, match="about 60 minute"):
        llm.chat([])
    assert fake.slept == []


def test_request_too_large_has_a_clear_message(fake):
    response = httpx.Response(413, request=httpx.Request("POST", "https://api.groq.com"))
    fake.install(groq.APIStatusError("too large", response=response, body=None))
    with pytest.raises(llm.LLMError, match="too large for your Groq plan"):
        llm.chat([])
    assert fake.slept == []
