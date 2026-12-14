from fastapi import APIRouter, Depends

from ...core.deps import get_instance_id
from ...core.plugins import Plugin
from . import service

router = APIRouter(prefix="/v1/weather", tags=["weather"])


@router.get("/forecast")
async def forecast(
    lat: float,
    lng: float,
    days: int = 7,
    instance_id: str = Depends(get_instance_id),
):
    return await service.get_forecast(lat, lng, days, instance_id)


@router.get("/day")
async def day(
    lat: float,
    lng: float,
    date: str,
    instance_id: str = Depends(get_instance_id),
):
    return await service.get_day(lat, lng, date, instance_id)


@router.get("/for-trip/{trip_id}")
async def for_trip(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
):
    return await service.forecast_for_trip(trip_id, instance_id)


async def weather_forecast(lat: float, lng: float, date: str, instance_id: str = "default") -> dict | None:
    return await service.get_day(lat, lng, date, instance_id)


plugin = Plugin(
    name="weather",
    version="0.1.0",
    description="Weather forecast via Open-Meteo (keyless) with cache. Hook: weather_forecast(lat, lng, date)",
    router=router,
    default_settings={
        "provider": "open-meteo",
        "cache_ttl_seconds": 3600,
        "forecast_days": 16,
    },
    hooks={"weather_forecast": weather_forecast},
)
