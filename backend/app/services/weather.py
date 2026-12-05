"""Open-Meteo forecast with a small in-memory cache, plus farm advice rules."""
import time
from datetime import datetime, timezone

import httpx

from app.config import settings

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"

# key -> (fetched_at_monotonic, fetched_at_utc, days)
_cache: dict[tuple[float, float], tuple[float, datetime, list[dict]]] = {}


async def fetch_forecast(lat: float, lon: float) -> tuple[list[dict], datetime, bool]:
    """Return (days, updated_at, cached). Coordinates are rounded so nearby farms share a cache entry."""
    key = (round(lat, 2), round(lon, 2))
    hit = _cache.get(key)
    if hit and time.monotonic() - hit[0] < settings.weather_cache_seconds:
        return hit[2], hit[1], True

    params = {
        "latitude": key[0],
        "longitude": key[1],
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max",
        "timezone": "Asia/Kolkata",
        "forecast_days": 3,
    }
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(FORECAST_URL, params=params)
        resp.raise_for_status()
        daily = resp.json()["daily"]

    days = [
        {
            "date": daily["time"][i],
            "temp_max": daily["temperature_2m_max"][i],
            "temp_min": daily["temperature_2m_min"][i],
            "rain_mm": daily["precipitation_sum"][i],
            "wind_max_kmh": daily["wind_speed_10m_max"][i],
        }
        for i in range(len(daily["time"]))
    ]
    updated = datetime.now(timezone.utc)
    _cache[key] = (time.monotonic(), updated, days)
    return days, updated, False


def advice_for(days: list[dict]) -> list[dict]:
    """Simple, explainable rules. Thresholds are starting points to tune with an agronomist."""
    tips: list[dict] = []
    if not days:
        return tips
    today = days[0]
    upcoming = days[1:3]

    rain_soon = [d for d in days[:2] if (d.get("rain_mm") or 0) >= 5]
    if rain_soon:
        when = "today" if rain_soon[0] is today else "tomorrow"
        tips.append({
            "kind": "rain",
            "title": f"Rain likely {when}",
            "detail": "Hold off spraying and applying fertilizer. Rain can wash them away.",
        })

    wind = today.get("wind_max_kmh") or 0
    if wind >= 15:
        tips.append({
            "kind": "wind",
            "title": "Windy today",
            "detail": "Avoid spraying. Drift wastes chemicals and can harm nearby crops.",
        })
    elif not rain_soon:
        tips.append({
            "kind": "wind",
            "title": "Calm and dry today",
            "detail": "If you need to spray, early morning or late evening is best.",
        })

    if (today.get("temp_max") or 0) >= 35 or any((d.get("temp_max") or 0) >= 35 for d in upcoming):
        tips.append({
            "kind": "heat",
            "title": "Hot days ahead",
            "detail": "Water crops in the evening or early morning to reduce loss.",
        })

    if not tips:
        tips.append({"kind": "info", "title": "No weather risks", "detail": "Normal field work is fine."})
    return tips
