"""Remembers the options returned by searches, so a booking draft can only refer to a REAL result."""
import time

MAX_OFFERS = 500
_OFFERS: dict = {}


def register(kind: str, options: list, search_params: dict) -> None:
    """Called by the search tools. Stores each option and how to search for it again."""
    for option in options:
        if len(_OFFERS) >= MAX_OFFERS:
            _OFFERS.pop(next(iter(_OFFERS)))   # drop the oldest
        _OFFERS[option["id"]] = {"kind": kind, "option": dict(option),
                                 "search_params": dict(search_params), "seen_at": time.time()}


def lookup(offer_id: str):
    return _OFFERS.get(offer_id)


def clear() -> None:
    _OFFERS.clear()