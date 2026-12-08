"""Booking drafts and the human confirmation gate. TEST bookings only: mock, or Duffel TEST mode.

The AI can call prepare_booking() and nothing else here. confirm_booking() is called only by the
app's Confirm button, after the person has reviewed the draft and approved it."""
import json
import re
import secrets
import time
from dataclasses import dataclass, field
from datetime import date, datetime

from travelmate import config, db, offers
from travelmate.tools import duffel, flights, hotels, liteapi
from travelmate.tools.common import ToolError

DRAFT_TTL_SECONDS = 15 * 60
AUDIT_LOG = config.PROJECT_ROOT / "booking_audit.log"
MOCK_NOTICE = "TEST BOOKING: no real reservation was made and no payment was taken."
DUFFEL_NOTICE = ("TEST BOOKING in Duffel test mode: no real reservation was made and no real money was "
                 "used. You can see it in your Duffel dashboard (test mode).")
LITEAPI_NOTICE = ("TEST BOOKING in the LiteAPI sandbox: simulated, so no real reservation was made and no "
                  "real money was used. You can see it in your LiteAPI dashboard (sandbox mode).")
PROVIDER_ERRORS = (duffel.DuffelError, liteapi.LiteApiError)
NOTICES = {"mock": MOCK_NOTICE, "duffel": DUFFEL_NOTICE, "liteapi": LITEAPI_NOTICE}
EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_PATTERN = re.compile(r"^\+[1-9]\d{6,14}$")            # E.164, e.g. +919876543210
NAME_PATTERN = re.compile(r"^[^\W\d_][^\W\d_ '\-]*(?:[ '\-][^\W\d_]+)*$")   # letters, spaces, ' and -
TITLES = ("mr", "ms", "mrs", "miss", "dr")
GENDERS = ("m", "f")


class BookingError(Exception):
    """A readable reason why a booking step was refused."""


class PriceChangedError(BookingError):
    """The price differs from what the person approved."""


@dataclass
class Draft:
    id: str
    kind: str                 # "flight" or "hotel"
    offer_id: str
    title: str
    total_price: float        # shown to the person, in their currency
    currency: str
    details: dict
    search_params: dict       # how to search again, to re-check a mock price
    created_at: float
    expires_at: float
    provider: str = "mock"    # "mock", "duffel" or "liteapi"
    provider_total: float = 0.0       # the exact amount the provider charges
    provider_currency: str = ""
    status: str = "pending"   # pending, confirmed, cancelled, expired, price_changed, unavailable, check_needed
    confirmation_code: str | None = None
    user_id: int | None = None        # the account that owns this draft (None = guest)
    _checkout_id: str | None = field(default=None, repr=False)   # Duffel quote / LiteAPI prebook id

    @property
    def travellers_needed(self) -> int:
        """How many travellers' details the provider needs (mock bookings only need the lead)."""
        if self.provider == "duffel":
            if self.kind == "flight":
                return len(self.details.get("passenger_ids") or [])
            return int(self.search_params.get("guests") or 1)
        if self.provider == "liteapi":
            return int(self.search_params.get("rooms") or 1)   # LiteAPI wants one guest name per room
        return 0

    @property
    def traveller_fields(self) -> tuple:
        """Which details are needed for each traveller (always given_name and family_name too)."""
        if self.provider == "duffel":
            return ("born_on", "title", "gender") if self.kind == "flight" else ("born_on",)
        return ()


_DRAFTS: dict = {}          # in-memory cache; the database is the lasting copy
_STORED = ("id", "kind", "offer_id", "title", "total_price", "currency", "details", "search_params",
           "created_at", "expires_at", "provider", "provider_total", "provider_currency", "status",
           "confirmation_code", "user_id")


def _persist(draft: Draft) -> None:
    """Save the draft to the database. A database problem is logged but never blocks the person."""
    row = {k: getattr(draft, k) for k in _STORED}
    row["checkout_id"] = draft._checkout_id
    try:
        db.save_draft(row)
    except Exception as exc:          # noqa: BLE001 - any database error
        _audit("db_error", draft, error=type(exc).__name__)


def _from_row(row: dict) -> Draft:
    fields = {k: row[k] for k in _STORED}
    draft = Draft(**fields)
    draft._checkout_id = row.get("checkout_id")
    return draft


def _audit(event: str, draft: Draft | None = None, **extra) -> None:
    """Append one line to the audit log. Never writes names, emails, phone numbers or birth dates."""
    record = {"time": datetime.now().isoformat(timespec="seconds"), "event": event}
    if draft:
        record.update(draft_id=draft.id, kind=draft.kind, provider=draft.provider, offer_id=draft.offer_id,
                      total=draft.provider_total, currency=draft.provider_currency)
    record.update(extra)
    try:
        with open(AUDIT_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except OSError:
        pass   # logging problems must never block the person


def _title(kind: str, o: dict) -> str:
    if kind == "flight":
        return f"{o['airline']}: {o['origin']} to {o['destination']} on {o['date']} at {o['departure_time']}"
    return f"{o['name']}: {o['nights']} night(s), {o['rooms']} room(s)"


def get_draft(draft_id: str, now: float | None = None) -> Draft | None:
    draft = _DRAFTS.get(draft_id)
    if draft is None:                 # not in memory (e.g. after a restart): load it from the database
        try:
            row = db.load_draft(draft_id)
        except Exception:             # noqa: BLE001
            row = None
        if row:
            draft = _DRAFTS[draft_id] = _from_row(row)
    if draft and draft.status == "pending" and (time.time() if now is None else now) > draft.expires_at:
        draft.status = "expired"
        _audit("expired", draft)
        _persist(draft)
    return draft


def list_user_drafts(user_id: int) -> list[Draft]:
    """Every draft and booking of one account, newest first."""
    try:
        rows = db.list_drafts(user_id)
    except Exception:                 # noqa: BLE001
        return []
    return [d for d in (get_draft(r["id"]) for r in rows) if d]


def assign_owner(draft_id: str, user_id: int | None) -> None:
    """Give an unowned draft (e.g. one the assistant prepared) to the logged-in account."""
    draft = get_draft(draft_id)
    if draft and user_id is not None and draft.user_id is None:
        draft.user_id = user_id
        _persist(draft)


def _check_owner(draft: Draft, user_id: int | None) -> None:
    if draft.user_id is not None and draft.user_id != user_id:
        _audit("rejected", draft, reason="not the owner")
        raise BookingError("This draft belongs to another account.")


def create_draft(offer_id: str, now: float | None = None, user_id: int | None = None) -> Draft:
    """Make a draft from a REAL search result. Nothing is booked."""
    now = time.time() if now is None else now
    entry = offers.lookup(str(offer_id))
    if entry is None:
        raise BookingError("That option was not found in any search result, so it cannot be booked. "
                           "Search again and choose one of the results.")
    offer_id = entry["option"]["id"]          # the real provider id, even if a short label was given
    for existing in list(_DRAFTS.values()):      # reuse a still-pending draft for the same option
        if (existing.offer_id == offer_id and existing.user_id == user_id
                and get_draft(existing.id, now).status == "pending"):
            return existing
    option = entry["option"]
    provider = option.get("provider", "mock")
    draft = Draft(id="DR-" + secrets.token_hex(4).upper(), kind=entry["kind"], offer_id=offer_id,
                  title=_title(entry["kind"], option), total_price=float(option["total_price"]),
                  currency=option["currency"], details=option, search_params=entry["search_params"],
                  created_at=now, expires_at=now + DRAFT_TTL_SECONDS, provider=provider,
                  provider_total=float(option.get("provider_total", option["total_price"])),
                  provider_currency=option.get("provider_currency", option["currency"]), user_id=user_id)
    _DRAFTS[draft.id] = draft
    _persist(draft)
    _audit("draft_created", draft)
    return draft


def cancel_draft(draft_id: str, user_id: int | None = None) -> None:
    draft = get_draft(draft_id)
    if draft and draft.status == "pending":
        _check_owner(draft, user_id)
        draft.status = "cancelled"
        _persist(draft)
        _audit("cancelled", draft)


# ------------------------------------------------------------------ price re-check
def _current_total(draft: Draft) -> float | None:
    """Ask the provider what this option costs NOW, in the provider's currency. None = gone."""
    if draft.provider == "duffel":
        return _duffel_current_total(draft)
    if draft.provider == "liteapi":
        return _liteapi_current_total(draft)
    if draft.kind == "flight":
        result = flights.search_flights(**draft.search_params)
    else:
        result = hotels.search_hotels(**draft.search_params)
    for option in result["options"]:
        if option["id"] == draft.offer_id:
            return float(option["total_price"])
    return None


def _duffel_current_total(draft: Draft) -> float | None:
    try:
        if draft.kind == "flight":
            offer = duffel.request("GET", f"/air/offers/{draft.offer_id}")
            if offer.get("total_currency") != draft.provider_currency:
                return None
            draft.details["provider_total_text"] = offer["total_amount"]
            return float(offer["total_amount"])
        # Hotels: get the rates for this search result, then a binding quote for the cheapest one.
        result = duffel.request("POST", f"/stays/search_results/{draft.offer_id}/actions/fetch_all_rates")
        rates = [r for room in ((result or {}).get("accommodation") or {}).get("rooms") or []
                 for r in room.get("rates") or []]
        rates = [r for r in rates if r.get("total_currency") == draft.provider_currency]
        if not rates:
            return None
        cheapest = min(rates, key=lambda r: float(r["total_amount"]))
        quote = duffel.request("POST", "/stays/quotes", body={"rate_id": cheapest["id"]})
        draft._checkout_id = quote["id"]
        return float(quote["total_amount"])
    except duffel.DuffelError as exc:
        if exc.status in (400, 404, 410, 422):    # expired or sold out
            return None
        raise BookingError(f"Could not re-check the price, so nothing was booked. {exc}")


def _liteapi_current_total(draft: Draft) -> float | None:
    """LiteAPI prebook: locks the rate for checkout and returns its current price."""
    try:
        data = liteapi.request("POST", liteapi.BOOK_URL, "/rates/prebook",
                               body={"offerId": draft.offer_id, "usePaymentSdk": False})
    except liteapi.LiteApiError as exc:
        if exc.status in (400, 404, 409, 410, 422):    # offer expired or sold out
            return None
        raise BookingError(f"Could not re-check the price, so nothing was booked. {exc}")
    price, currency = (data or {}).get("price"), (data or {}).get("currency")
    if price is None:   # fall back to the offer price inside the prebook reply
        rate = (((data or {}).get("roomTypes") or [{}])[0]).get("offerRetailRate") or {}
        price, currency = rate.get("amount"), rate.get("currency")
    if price is None or not data.get("prebookId") or (currency and currency != draft.provider_currency):
        return None
    draft._checkout_id = data["prebookId"]
    return float(price)


# ------------------------------------------------------------------ traveller details
def _validate_lead(passenger: dict) -> tuple[str, str]:
    name = str((passenger or {}).get("name", "")).strip()
    email = str((passenger or {}).get("email", "")).strip()
    if len(name) < 2 or not EMAIL_PATTERN.match(email):
        raise BookingError("Please enter the traveller's full name and a valid email address.")
    return name, email


def _validate_travellers(draft: Draft, passenger: dict) -> list[dict]:
    """Duffel needs details for every traveller. Returns cleaned copies; raises BookingError if wrong."""
    needed = draft.travellers_needed
    if not needed:
        return []
    travellers = (passenger or {}).get("travellers") or []
    if len(travellers) != needed:
        raise BookingError(f"Please enter details for all {needed} traveller(s).")
    phone = str(passenger.get("phone_number", "")).replace(" ", "").strip()
    if not PHONE_PATTERN.match(phone):
        raise BookingError("Please enter a phone number with country code, for example +919876543210.")
    cleaned = []
    for n, t in enumerate(travellers, start=1):
        given = str(t.get("given_name", "")).strip()
        family = str(t.get("family_name", "")).strip()
        if not (NAME_PATTERN.match(given) and NAME_PATTERN.match(family)):
            raise BookingError(f"Traveller {n}: please enter a first and last name using letters only.")
        item = {"given_name": given, "family_name": family}
        if "born_on" in draft.traveller_fields:
            try:
                born = date.fromisoformat(str(t.get("born_on", "")))
            except ValueError:
                raise BookingError(f"Traveller {n}: please enter a date of birth.")
            if born >= date.today() or (date.today() - born).days > 120 * 365:
                raise BookingError(f"Traveller {n}: that date of birth does not look right.")
            if (date.today() - born).days < 18 * 365:
                raise BookingError(f"Traveller {n}: this version only books adult travellers (18+).")
            item["born_on"] = born.isoformat()
        if "title" in draft.traveller_fields:
            title, gender = str(t.get("title", "")).lower(), str(t.get("gender", "")).lower()
            if title not in TITLES or gender not in GENDERS:
                raise BookingError(f"Traveller {n}: please choose a title and gender.")
            item.update(title=title, gender=gender)
        cleaned.append(item)
    return cleaned


# ------------------------------------------------------------------ placing the booking
def _place_duffel_booking(draft: Draft, email: str, phone: str, travellers: list[dict]) -> str:
    """Create the TEST booking at Duffel. Returns the booking reference."""
    if config.duffel_status() != "test":            # belt and braces: never with a live token
        raise BookingError("Only Duffel TEST mode is allowed. Nothing was booked.")
    if draft.kind == "flight":
        passengers = [dict(t, id=pid, email=email, phone_number=phone)
                      for t, pid in zip(travellers, draft.details["passenger_ids"])]
        order = duffel.request("POST", "/air/orders", body={
            "type": "instant", "selected_offers": [draft.offer_id], "passengers": passengers,
            "payments": [{"type": "balance", "currency": draft.provider_currency,
                          "amount": draft.details["provider_total_text"]}]})
        if order.get("live_mode"):
            _audit("ALERT_live_order", draft, order_id=order.get("id"))
        return order.get("booking_reference") or order["id"]
    booked = duffel.request("POST", "/stays/bookings", body={
        "quote_id": draft._checkout_id, "email": email, "phone_number": phone, "guests": travellers})
    if booked.get("live_mode"):
        _audit("ALERT_live_order", draft, order_id=booked.get("id"))
    return booked.get("reference") or booked.get("confirmation") or booked["id"]


def _place_liteapi_booking(draft: Draft, name: str, email: str, phone: str, travellers: list[dict]) -> str:
    """Create the simulated booking in the LiteAPI SANDBOX. Returns the booking reference."""
    if config.liteapi_status() != "test":           # never with a production key
        raise BookingError("Only the LiteAPI SANDBOX is allowed. Nothing was booked.")
    lead_first, _, lead_last = name.partition(" ")
    booked = liteapi.request("POST", liteapi.BOOK_URL, "/rates/book", body={
        "prebookId": draft._checkout_id,
        "clientReference": draft.id,          # LiteAPI uses this to refuse a duplicate booking
        "holder": {"firstName": lead_first, "lastName": lead_last or lead_first, "email": email, "phone": phone},
        "guests": [{"occupancyNumber": n, "firstName": t["given_name"], "lastName": t["family_name"],
                    "email": email} for n, t in enumerate(travellers, start=1)],
        "payment": {"method": "ACC_CREDIT_CARD"}})   # sandbox: simulated card payment
    if booked.get("sandbox") is False:
        _audit("ALERT_live_order", draft, order_id=booked.get("bookingId"))
    if str(booked.get("status", "CONFIRMED")).upper() != "CONFIRMED":
        raise liteapi.LiteApiError(f"LiteAPI did not confirm the booking (status {booked.get('status')}).")
    return booked.get("hotelConfirmationCode") or booked["bookingId"]


def confirm_booking(draft_id: str, passenger: dict, user_confirmed, now: float | None = None,
                    user_id: int | None = None) -> dict:
    """Make a TEST booking. Only the app's Confirm button calls this, never the AI.

    passenger = {"name", "email"} for sample bookings. Duffel and LiteAPI bookings also need
    "phone_number" and "travellers": one dict each with given_name, family_name and the fields
    listed in draft.traveller_fields."""
    if user_confirmed is not True:
        _audit("rejected", reason="no explicit approval", draft_id=draft_id)
        raise BookingError("Booking needs your explicit approval. Tick the approval box first.")
    if config.BOOKING_MODE != "test":
        raise BookingError("Real bookings are not enabled in this version.")

    draft = get_draft(draft_id, now)
    if draft is None:
        raise BookingError("Draft not found.")
    _check_owner(draft, user_id)
    try:
        return _confirm(draft, passenger)
    finally:
        _persist(draft)               # whatever happened (booked, refused, check needed) is saved


def _confirm(draft: Draft, passenger: dict) -> dict:
    if draft.status != "pending":
        _audit("rejected", draft, reason=f"status is {draft.status}")
        hint = "" if draft.status in ("confirmed", "check_needed") else " Please prepare a new draft."
        raise BookingError(f"This draft cannot be booked because it is {draft.status.replace('_', ' ')}.{hint}")

    name, email = _validate_lead(passenger)
    travellers = _validate_travellers(draft, passenger)

    current = _current_total(draft)           # re-check the price right before booking
    if current is None:
        draft.status = "unavailable"
        _audit("unavailable", draft)
        raise BookingError("This option is no longer available. Nothing was booked. Please search again.")
    if abs(current - draft.provider_total) > 0.01:
        old = draft.provider_total
        draft.status = "price_changed"
        _audit("price_changed", draft, old_total=old, new_total=current)
        raise PriceChangedError(f"The price changed from {old:,.2f} to {current:,.2f} {draft.provider_currency}. "
                                "Nothing was booked. Please prepare a new draft and review it.")

    if draft.provider in ("duffel", "liteapi"):
        label = "Duffel" if draft.provider == "duffel" else "LiteAPI"
        phone = passenger["phone_number"].replace(" ", "")
        try:
            if draft.provider == "duffel":
                code = _place_duffel_booking(draft, email, phone, travellers)
            else:
                code = _place_liteapi_booking(draft, name, email, phone, travellers)
        except PROVIDER_ERRORS as exc:
            if exc.outcome_unknown:
                draft.status = "check_needed"     # do NOT retry: it may have gone through
                _audit("outcome_unknown", draft)
                raise BookingError(f"We could not tell whether the test booking went through. Do not try "
                                   f"again: check the bookings in your {label} dashboard (test mode) first.")
            _audit("provider_refused", draft, status=exc.status)
            raise BookingError(f"{label} did not accept the test booking, so nothing was booked. {exc}")
        notice = DUFFEL_NOTICE if draft.provider == "duffel" else LITEAPI_NOTICE
    else:
        code = "MOCK-" + secrets.token_hex(3).upper()
        notice = MOCK_NOTICE

    draft.status = "confirmed"
    draft.confirmation_code = code
    _audit("confirmed", draft)
    return {"confirmation_code": code, "title": draft.title, "kind": draft.kind,
            "total_price": draft.total_price, "currency": draft.currency, "traveller": name,
            "provider": draft.provider, "notice": notice}


def prepare_booking(offer_id: str) -> dict:
    """The ONLY booking function the AI can call. It makes a draft and nothing else."""
    try:
        draft = create_draft(offer_id)
    except BookingError as exc:
        raise ToolError(str(exc))
    return {"status": "DRAFT_ONLY_NOT_BOOKED", "draft_id": draft.id, "title": draft.title,
            "total_price": draft.total_price, "currency": draft.currency, "expires_in_minutes": 15,
            "message": "This is only a draft. Nothing has been booked or paid. Tell the user to review "
                       "it and confirm it in the Bookings tab. You cannot confirm it."}
