"""Small Duffel API client, used in TEST MODE only (tokens starting with duffel_test_).

Docs: https://duffel.com/docs. In test mode nothing is really booked and the balance is unlimited.
The token is sent only in the Authorization header and never appears in error messages."""
import time

import requests

from travelmate import config
from travelmate.tools.common import ToolError, get_json, spend_api_call

BASE_URL = "https://api.duffel.com"
API_VERSION = "v2"
TIMEOUT_SECONDS = 40          # flight searches ask many airlines, so allow a little longer
FX_URL = "https://api.frankfurter.dev/v1/latest"   # free ECB exchange rates, no key needed


class DuffelError(ToolError):
    """A readable Duffel problem. status is the HTTP status (None if there was no reply)."""

    def __init__(self, message: str, status: int | None = None, outcome_unknown: bool = False):
        super().__init__(message)
        self.status = status
        self.outcome_unknown = outcome_unknown   # True if a booking request may or may not have worked


def _headers() -> dict:
    status = config.duffel_status()
    if status == "refused_live":
        raise DuffelError("Only Duffel TEST tokens (starting with duffel_test_) are allowed in this app.")
    if status != "test":
        raise DuffelError("DUFFEL_ACCESS_TOKEN is not set in .env.")
    return {"Authorization": f"Bearer {config.DUFFEL_ACCESS_TOKEN}", "Duffel-Version": API_VERSION,
            "Accept": "application/json", "Content-Type": "application/json",
            "Accept-Encoding": "gzip"}


def _first_error_message(response) -> str:
    try:
        errors = response.json().get("errors") or []
        return (errors[0].get("message") or errors[0].get("title") or "").strip()
    except (ValueError, AttributeError, IndexError):
        return ""


def request(method: str, path: str, body: dict | None = None, params: dict | None = None) -> dict:
    """Call Duffel and return the "data" part of the reply.

    GET requests are retried once after a timeout. POST requests are NEVER retried, because a
    booking might have gone through even though the reply was lost."""
    headers = _headers()
    spend_api_call()
    attempts = 2 if method == "GET" else 1
    response = None
    for attempt in range(attempts):
        try:
            response = requests.request(method, BASE_URL + path, headers=headers, params=params,
                                        json={"data": body} if body is not None else None,
                                        timeout=TIMEOUT_SECONDS)
            break
        except requests.Timeout:
            if attempt == attempts - 1:
                raise DuffelError("Duffel took too long to respond.", outcome_unknown=(method != "GET"))
        except requests.RequestException:
            raise DuffelError("Could not reach Duffel. Check your internet connection.",
                              outcome_unknown=(method != "GET"))

    if response.status_code == 401:
        raise DuffelError("Duffel rejected the access token. Check DUFFEL_ACCESS_TOKEN in .env.", 401)
    if response.status_code == 403:
        raise DuffelError("This Duffel account is not allowed to use that feature "
                          "(Stays needs access approved by Duffel).", 403)
    if response.status_code == 429:
        raise DuffelError("Duffel rate limit reached. Try again in a minute.", 429)
    if response.status_code >= 500:
        raise DuffelError(f"Duffel had a server problem (status {response.status_code}).",
                          response.status_code, outcome_unknown=(method != "GET"))
    if not response.ok:
        detail = _first_error_message(response)
        raise DuffelError(f"Duffel refused the request (status {response.status_code})"
                          + (f": {detail}" if detail else "."), response.status_code)
    try:
        return response.json().get("data")
    except (ValueError, AttributeError):
        raise DuffelError("Duffel sent a reply that could not be read.", response.status_code)


# ------------------------------------------------------------------ places
_IATA_CACHE: dict = {}


def resolve_iata(place: str) -> tuple[str, str]:
    """'Pune, Maharashtra, India' -> ('PNQ', 'Pune'). A 3-letter code like 'GOI' is used as is."""
    text = (place or "").strip()
    if len(text) == 3 and text.isalpha():
        return text.upper(), text.upper()
    key = text.lower()
    if key in _IATA_CACHE:
        return _IATA_CACHE[key]
    name = text.split(",")[0].strip()
    if len(name) < 2:
        raise DuffelError(f"Could not find an airport for '{place}'.")
    results = request("GET", "/places/suggestions", params={"query": name}) or []
    hint = " ".join(text.lower().split(",")[1:])
    # Prefer a city (covers all its airports), then an airport; and prefer a country match.
    def score(p):
        country = (p.get("iata_country_code") or "").lower()
        city_name = (p.get("city_name") or p.get("name") or "").lower()
        return (name.lower() in city_name, p.get("type") == "city", bool(country and country in hint))
    candidates = [p for p in results if p.get("iata_code")]
    if not candidates:
        raise DuffelError(f"Could not find an airport for '{place}'. Try the nearest big city.")
    best = max(candidates, key=score)
    answer = (best["iata_code"], best.get("city_name") or best.get("name") or name)
    _IATA_CACHE[key] = answer
    return answer


# ------------------------------------------------------------------ currency
_FX_CACHE: dict = {}


def convert(amount: float, from_cur: str, to_cur: str) -> float | None:
    """Approximate conversion with daily ECB rates. Returns None if no rate is available."""
    from_cur, to_cur = from_cur.upper(), to_cur.upper()
    if from_cur == to_cur:
        return round(amount, 2)
    key = (from_cur, to_cur, time.strftime("%Y-%m-%d"))
    if key not in _FX_CACHE:
        try:
            data = get_json(FX_URL, {"base": from_cur, "symbols": to_cur})
            _FX_CACHE[key] = float(data["rates"][to_cur])
        except (ToolError, KeyError, TypeError, ValueError):
            return None
    return round(amount * _FX_CACHE[key], 0 if to_cur == "INR" else 2)
