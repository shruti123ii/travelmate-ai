"""Real weather forecasts from Open-Meteo (free, no API key)."""
from datetime import date, timedelta

from travelmate.tools.common import ToolError, geocode_city, get_json

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 16   # forecasts only reach about 16 days ahead

WEATHER_CODES = {
    0: "clear sky", 1: "mostly clear", 2: "partly cloudy", 3: "overcast", 45: "fog", 48: "fog",
    51: "light drizzle", 53: "drizzle", 55: "heavy drizzle", 61: "light rain", 63: "rain",
    65: "heavy rain", 71: "light snow", 73: "snow", 75: "heavy snow", 80: "rain showers",
    81: "rain showers", 82: "violent rain showers", 95: "thunderstorm",
    96: "thunderstorm with hail", 99: "thunderstorm with hail",
}
SOURCE = "Open-Meteo (real forecast). Weather data by Open-Meteo.com"


def _at(values, i):
    return values[i] if values and i < len(values) else None


def get_weather(city: str, start_date: str, end_date: str) -> dict:
    try:
        start, end = date.fromisoformat(start_date), date.fromisoformat(end_date)
    except (TypeError, ValueError):
        raise ToolError("Dates must be in YYYY-MM-DD format.")
    if end < start:
        raise ToolError("end_date is before start_date.")

    today = date.today()
    last_day = today + timedelta(days=FORECAST_DAYS - 1)
    if end < today:
        raise ToolError("Those dates are in the past.")
    start_c, end_c = max(start, today), min(end, last_day)
    if start_c > end_c:
        return {"data_source": SOURCE, "city": city, "days": [],
                "note": f"Forecasts only cover the next {FORECAST_DAYS} days, so there is no "
                        "forecast for these dates yet. Check again closer to the trip."}

    lat, lon, label = geocode_city(city)
    data = get_json(FORECAST_URL, {
        "latitude": lat, "longitude": lon, "timezone": "auto",
        "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "start_date": start_c.isoformat(), "end_date": end_c.isoformat(),
    })
    daily = data.get("daily") or {}
    days = []
    for i, day in enumerate(daily.get("time") or []):
        days.append({
            "date": day,
            "summary": WEATHER_CODES.get(_at(daily.get("weather_code"), i), "mixed conditions"),
            "high_c": _at(daily.get("temperature_2m_max"), i),
            "low_c": _at(daily.get("temperature_2m_min"), i),
            "rain_chance_percent": _at(daily.get("precipitation_probability_max"), i),
        })
    result = {"data_source": SOURCE, "city": label, "days": days}
    if (start_c, end_c) != (start, end):
        result["note"] = f"Forecast only available for {start_c} to {end_c}."
    return result