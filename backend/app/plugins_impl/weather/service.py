from datetime import date, datetime, timezone

import httpx

from ...core import couch, plugins
from ...core.config import settings

OPEN_METEO = "https://api.open-meteo.com/v1/forecast"

WMO_CODES = {
    0: "clear", 1: "mainly clear", 2: "partly cloudy", 3: "overcast",
    45: "fog", 48: "rime fog",
    51: "light drizzle", 53: "drizzle", 55: "dense drizzle",
    61: "light rain", 63: "rain", 65: "heavy rain",
    71: "light snow", 73: "snow", 75: "heavy snow", 77: "snow grains",
    80: "light showers", 81: "showers", 82: "heavy showers",
    95: "thunderstorm", 96: "thunderstorm hail", 99: "heavy thunderstorm hail",
}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _fetch_open_meteo(lat: float, lng: float, days: int) -> dict:
    params = {
        "latitude": lat,
        "longitude": lng,
        "daily": (
            "temperature_2m_max,temperature_2m_min,"
            "precipitation_probability_max,weathercode"
        ),
        "timezone": "auto",
        "forecast_days": days,
    }
    async with httpx.AsyncClient(timeout=15.0) as http:
        resp = await http.get(OPEN_METEO, params=params)
        resp.raise_for_status()
        data = resp.json()
    daily = data.get("daily", {})
    times = daily.get("time", [])

    def col(name):
        return daily.get(name, [None] * len(times))

    days_out = []
    for i, d in enumerate(times):
        code = col("weathercode")[i]
        days_out.append(
            {
                "date": d,
                "temp_max": col("temperature_2m_max")[i],
                "temp_min": col("temperature_2m_min")[i],
                "precipitation_probability": col("precipitation_probability_max")[i],
                "weathercode": code,
                "description": WMO_CODES.get(code, "unknown"),
            }
        )
    return {"lat": lat, "lng": lng, "days": days_out}


async def _cached(lat: float, lng: float, days: int, instance_id: str) -> dict | None:
    key = f"{round(lat, 4)},{round(lng, 4)}:{days}"
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "weather_cache", "instance_id": instance_id, "key": key}
    )
    if not docs:
        return None
    doc = docs[0]
    psettings = await plugins.get_settings(instance_id, "weather")
    ttl = int(psettings.get("cache_ttl_seconds", 3600))
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(doc["fetched_at"])).total_seconds()
    if age > ttl:
        return None
    return doc["data"]


async def get_forecast(lat: float, lng: float, days: int, instance_id: str) -> dict:
    psettings = await plugins.get_settings(instance_id, "weather")
    max_days = int(psettings.get("forecast_days", 16))
    days = max(1, min(days, max_days))
    cached = await _cached(lat, lng, days, instance_id)
    if cached is not None:
        return {**cached, "cached": True}
    data = await _fetch_open_meteo(lat, lng, days)
    key = f"{round(lat, 4)},{round(lng, 4)}:{days}"
    await couch.db.put_doc(
        settings.couchdb_db,
        {
            "_id": f"weather_cache:{instance_id}:{key}",
            "type": "weather_cache",
            "instance_id": instance_id,
            "key": key,
            "data": data,
            "fetched_at": utcnow(),
        },
    )
    return data


async def get_day(lat: float, lng: float, day: str, instance_id: str) -> dict | None:
    forecast = await get_forecast(lat, lng, 16, instance_id)
    for d in forecast["days"]:
        if d["date"] == day:
            return d
    return None


async def forecast_for_trip(trip_id: str, instance_id: str) -> dict:

    trip = await couch.db.get_doc(settings.couchdb_db, trip_id)
    if trip.get("instance_id") != instance_id:
        from fastapi import HTTPException, status

        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    pois = await couch.db.find_docs(settings.couchdb_db, {"type": "poi", "instance_id": instance_id})
    trip_pois = [
        p for p in pois
        if trip_id in (p.get("trip_ids") or [p.get("trip_id")]) and p.get("latitude") is not None
    ]
    if not trip_pois:
        return {"trip_id": trip_id, "forecast": None, "reason": "no POI with coordinates assigned to this trip"}
    poi = trip_pois[0]
    days = 16
    if trip.get("start_date") and trip.get("end_date"):
        try:
            days = max(1, (date.fromisoformat(trip["end_date"]) - date.fromisoformat(trip["start_date"])).days + 1)
        except ValueError:
            pass
    forecast = await get_forecast(poi["latitude"], poi["longitude"], days, instance_id)
    return {"trip_id": trip_id, "poi": {"id": poi["_id"], "name": poi.get("name")}, "forecast": forecast}
