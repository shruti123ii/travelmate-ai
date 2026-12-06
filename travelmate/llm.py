"""The only file that talks to Groq. Everything else calls chat() from here."""
import groq
from groq import Groq

from travelmate import config


class LLMError(Exception):
    """A friendly, readable error for problems talking to the AI model."""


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

    try:
        response = get_client().chat.completions.create(**request)
    except groq.AuthenticationError:
        raise LLMError("Groq rejected your API key. Check GROQ_API_KEY in .env.")
    except groq.NotFoundError:
        raise LLMError(f"Model '{config.GROQ_MODEL}' was not found. "
                       "Run test_llm.py to see available models, then edit GROQ_MODEL in .env.")
    except groq.RateLimitError:
        raise LLMError("Groq rate limit reached. Wait a minute and try again.")
    except groq.APIConnectionError:
        raise LLMError("Could not reach Groq. Check your internet connection.")
    except groq.APIStatusError as exc:
        raise LLMError(f"Groq returned an error (status {exc.status_code}): {exc.message}")

    return response.choices[0].message


def list_models() -> list[str]:
    """Return the model IDs available to your account."""
    try:
        return sorted(m.id for m in get_client().models.list().data)
    except groq.APIError as exc:
        raise LLMError(f"Could not list models: {exc}")