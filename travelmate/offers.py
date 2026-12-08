"""Remembers the options returned by searches, so a booking draft can only refer to a REAL result.

Each option also gets a short label (F1, F2 for flights, H1, H2 for hotels). The AI sees the label
instead of the provider's id, which can be hundreds of characters long (LiteAPI) and would waste
the AI's limited token budget. The app translates the label back to the real id."""
import time

MAX_OFFERS = 500
_OFFERS: dict = {}     # real id -> entry
_ALIASES: dict = {}    # short label -> real id
_SHORT: dict = {}      # real id -> short label
_counter = {"F": 0, "H": 0}


def register(kind: str, options: list, search_params: dict) -> None:
    """Called by the search tools. Stores each option and how to search for it again."""
    prefix = "F" if kind == "flight" else "H"
    for option in options:
        if len(_OFFERS) >= MAX_OFFERS:
            old = next(iter(_OFFERS))          # drop the oldest
            _OFFERS.pop(old)
            _ALIASES.pop(_SHORT.pop(old, None), None)
        real_id = option["id"]
        _OFFERS[real_id] = {"kind": kind, "option": dict(option),
                            "search_params": dict(search_params), "seen_at": time.time()}
        if real_id not in _SHORT:
            _counter[prefix] += 1
            label = f"{prefix}{_counter[prefix]}"
            _SHORT[real_id], _ALIASES[label] = label, real_id


def short_id(real_id: str) -> str:
    """The short label the AI sees (the real id itself if it has no label)."""
    return _SHORT.get(real_id, real_id)


def lookup(offer_id: str):
    """Find an option by its real id or by its short label."""
    offer_id = str(offer_id).strip()
    return _OFFERS.get(offer_id) or _OFFERS.get(_ALIASES.get(offer_id.upper(), ""))


def clear() -> None:
    _OFFERS.clear()
    _ALIASES.clear()
    _SHORT.clear()
    _counter.update(F=0, H=0)
