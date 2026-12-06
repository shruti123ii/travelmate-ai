"""Budget maths, done in Python because language models are unreliable at arithmetic."""
from travelmate.tools.common import ToolError
from travelmate.tools.flights import RATE_FROM_INR

# Rough ESTIMATES per person per day at "standard" style, in INR. Not real quotes.
DAILY_ESTIMATES_INR = {"food": 900, "local transport": 400, "activities and entry fees": 600}
STYLE_MULTIPLIER = {"budget": 0.7, "standard": 1.0, "comfort": 1.6}
CONTINGENCY_RATE = 0.10   # 10% buffer for things we cannot predict


def _round(amount: float, currency: str) -> float:
    return round(amount, 0 if currency == "INR" else 2)


def calculate_budget(travellers, days, currency, budget_amount, flight_outbound_total,
                     flight_return_total=None, hotel_total=0.0, style="standard") -> dict:
    currency = (currency or "").upper()
    if currency not in RATE_FROM_INR:
        raise ToolError(f"Supported currencies: {list(RATE_FROM_INR)}")
    if style not in STYLE_MULTIPLIER:
        raise ToolError(f"style must be one of {list(STYLE_MULTIPLIER)}")
    try:
        travellers, days = int(travellers), int(days)
        budget_amount = float(budget_amount)
        outbound = float(flight_outbound_total)
        hotel = float(hotel_total or 0)
        return_flight = None if flight_return_total in (None, "") else float(flight_return_total)
    except (TypeError, ValueError):
        raise ToolError("Travellers, days and all prices must be numbers.")
    if travellers < 1 or days < 1:
        raise ToolError("Travellers and days must be at least 1.")

    notes = ["Flights and hotel use the prices from the search results (sample, test-mode or sandbox data, not real quotes). Food, transport, activities and the "
             "contingency are rough ESTIMATES, not quotes."]
    if return_flight is None:
        return_flight = outbound
        notes.append("No return flight price was given, so I assumed it costs the same as the outbound flight.")

    items = [
        {"label": "Outbound flights", "amount": outbound, "kind": "search price (not a real quote)"},
        {"label": "Return flights", "amount": return_flight, "kind": "search price (not a real quote)"},
        {"label": "Hotel", "amount": hotel, "kind": "search price (not a real quote)"},
    ]
    for label, inr in DAILY_ESTIMATES_INR.items():
        per_day = inr * RATE_FROM_INR[currency] * STYLE_MULTIPLIER[style]
        items.append({"label": f"{label.capitalize()} ({style} style)",
                      "amount": per_day * travellers * days, "kind": "estimate"})

    subtotal = sum(i["amount"] for i in items)
    items.append({"label": "Contingency (10%)", "amount": subtotal * CONTINGENCY_RATE, "kind": "estimate"})
    for i in items:
        i["amount"] = _round(i["amount"], currency)

    total = _round(sum(i["amount"] for i in items), currency)
    remaining = _round(budget_amount - total, currency)
    within = remaining >= 0
    if within:
        notes.append(f"Within budget, with about {remaining:,.0f} {currency} to spare.")
    else:
        notes.append(f"Over budget by about {-remaining:,.0f} {currency}. Ideas: choose a cheaper hotel "
                     "tier, use the 'budget' style, travel on different dates, or shorten the trip.")

    return {
        "currency": currency, "budget": budget_amount, "items": items,
        "total_estimated": total, "remaining": remaining, "within_budget": within,
        "percent_of_budget_used": round(total / budget_amount * 100, 1) if budget_amount > 0 else None,
        "cost_per_person": _round(total / travellers, currency), "notes": notes,
    }