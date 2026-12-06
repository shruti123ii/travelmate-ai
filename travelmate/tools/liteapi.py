"""Small LiteAPI (Nuitee) client for hotels, used with SANDBOX keys only (sand_... or sandbox_...).

Docs: https://docs.liteapi.travel. Sandbox bookings are simulated: no real reservation, no real payment.
The key is sent only in the X-API-Key header and never appears in error messages."""
import requests

from travelmate import config
from travelmate.tools.common import ToolError, spend_api_call

SEARCH_URL = "https://api.liteapi.travel/v3.0"    # hotel data and rates
BOOK_URL = "https://book.liteapi.travel/v3.0"     # prebook and book
TIMEOUT_SECONDS = 40


class LiteApiError(ToolError):
    """A readable LiteAPI problem. status is the HTTP status (None if there was no reply)."""

    def __init__(self, message: str, status: int | None = None, outcome_unknown: bool = False):
        super().__init__(message)
        self.status = status
        self.outcome_unknown = outcome_unknown   # True if a booking request may or may not have worked


def _headers() -> dict:
    status = config.liteapi_status()
    if status == "refused_live":
        raise LiteApiError("Only LiteAPI SANDBOX keys (starting with sand_) are allowed in this app.")
    if status != "test":
        raise LiteApiError("LITEAPI_KEY is not set in .env.")
    return {"X-API-Key": config.LITEAPI_KEY, "Accept": "application/json",
            "Content-Type": "application/json"}


def _error_message(response) -> str:
    try:
        error = response.json().get("error") or {}
        if isinstance(error, dict):
            return str(error.get("message") or error.get("description") or "").strip()
        return str(error).strip()
    except (ValueError, AttributeError):
        return ""


def request(method: str, base: str, path: str, body: dict | None = None, full: bool = False) -> dict:
    """Call LiteAPI and return the "data" part of the reply (or the whole reply if full=True).

    GET requests are retried once after a timeout. POST requests are NEVER retried."""
    headers = _headers()
    spend_api_call()
    attempts = 2 if method == "GET" else 1
    response = None
    for attempt in range(attempts):
        try:
            response = requests.request(method, base + path, headers=headers, json=body,
                                        timeout=TIMEOUT_SECONDS)
            break
        except requests.Timeout:
            if attempt == attempts - 1:
                raise LiteApiError("LiteAPI took too long to respond.", outcome_unknown=(method != "GET"))
        except requests.RequestException:
            raise LiteApiError("Could not reach LiteAPI. Check your internet connection.",
                               outcome_unknown=(method != "GET"))

    if response.status_code in (401, 403):
        raise LiteApiError("LiteAPI rejected the key. Check LITEAPI_KEY in .env.", response.status_code)
    if response.status_code == 429:
        raise LiteApiError("LiteAPI rate limit reached. Try again in a minute.", 429)
    if response.status_code >= 500:
        raise LiteApiError(f"LiteAPI had a server problem (status {response.status_code}).",
                           response.status_code, outcome_unknown=(method != "GET"))
    if not response.ok:
        detail = _error_message(response)
        raise LiteApiError(f"LiteAPI refused the request (status {response.status_code})"
                           + (f": {detail}" if detail else "."), response.status_code)
    try:
        reply = response.json()
        return reply if full else reply.get("data")
    except (ValueError, AttributeError):
        raise LiteApiError("LiteAPI sent a reply that could not be read.", response.status_code)
