"""The only file that talks to Groq. Everything else calls chat() from here."""
import time

import groq
from groq import Groq

from travelmate import config


class LLMError(Exception):
    """A friendly, readable error for problems talking to the AI model."""


class RequestTooLargeError(LLMError):
    """One request was bigger than the plan's per-minute token limit (HTTP 413)."""


MAX_RATE_LIMIT_WAIT = 75     # seconds we are willing to wait in total for Groq's per-minute limit
DEFAULT_WAIT = 20            # used when Groq does not say how long to wait
on_wait = None               # optional callback(seconds) so the app can show "waiting..."
_sleep = time.sleep          # replaced in tests


def _retry_after(exc) -> float:
    """Seconds Groq asks us to wait (from the retry-after header), or a sensible default."""
    try:
        value = float(exc.response.headers.get("retry-after"))
        return value if value > 0 else DEFAULT_WAIT
    except (AttributeError, TypeError, ValueError):
        return DEFAULT_WAIT


_client = None


def get_client() -> Groq:
    """Create the Groq client once and reuse it."""
    global _client
    if _client is None:
        # timeout: give up after 30 seconds. max_retries: retry briefly on hiccups.
        _client = Groq(api_key=config.require_groq_key(), timeout=30.0, max_retries=2)
    return _client


def chat(messages: list, tools: list | None = None,
         temperature: float = 0.2, max_tokens: int = 1500):
    """Send a conversation to the model and return its reply message.

    messages: list like [{"role": "user", "content": "Hi"}]
    tools:    optional list of tool definitions the model may call
    """
    request = {
        "model": config.GROQ_MODEL,
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    if tools:
        request["tools"] = tools
        request["tool_choice"] = "auto"  # the model decides whether a tool is needed

    waited = 0.0
    while True:
        try:
            response = get_client().chat.completions.create(**request)
            break
        except groq.RateLimitError as exc:   # per-minute limit: wait as Groq asks, then try again
            asked = _retry_after(exc)
            if asked > MAX_RATE_LIMIT_WAIT:           # e.g. the daily limit: no point waiting here
                minutes = max(1, round(asked / 60))
                raise LLMError(f"Groq's usage limit is reached and resets in about {minutes} minute(s). "
                               "Try again later, or use a different GROQ_MODEL in .env.")
            pause = min(asked + 1, MAX_RATE_LIMIT_WAIT - waited)
            if pause <= 0:
                raise LLMError("Groq's per-minute limit is still reached after waiting. "
                               "Wait a minute and try again.")
            if on_wait:
                on_wait(pause)
            _sleep(pause)
            waited += pause
        except groq.APIError as exc:
            _raise_friendly(exc)
    return response.choices[0].message


def _raise_friendly(exc) -> None:
    """Turn a Groq error into a readable LLMError."""
    try:
        raise exc
    except groq.AuthenticationError:
        raise LLMError("Groq rejected your API key. Check GROQ_API_KEY in .env.")
    except groq.NotFoundError:
        raise LLMError(f"Model '{config.GROQ_MODEL}' was not found. "
                       "Run test_llm.py to see available models, then edit GROQ_MODEL in .env.")
    except groq.APIConnectionError:
        raise LLMError("Could not reach Groq. Check your internet connection.")
    except groq.APIStatusError as exc:
        if exc.status_code == 413:
            raise RequestTooLargeError("This trip needed a request too large for your Groq plan's per-minute token "
                           "limit. Try fewer days, or wait a minute and try again. You can also lower "
                           "MAX_REQUEST_TOKENS or MAX_REPLY_TOKENS in .env.")
        raise LLMError(f"Groq returned an error (status {exc.status_code}): {exc.message}")
    except groq.APIError as other:
        raise LLMError(f"Groq error: {other}")


def list_models() -> list[str]:
    """Return the model IDs available to your account."""
    try:
        return sorted(m.id for m in get_client().models.list().data)
    except groq.APIError as exc:
        raise LLMError(f"Could not list models: {exc}")