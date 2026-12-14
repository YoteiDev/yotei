import asyncio

from fastapi.testclient import TestClient

from app.core import plugins
from app.core.config import settings
from app.main import app
from app.plugins_impl.weather import service as weather_service

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}

FAKE_DAILY = {
    "daily": {
        "time": ["2026-07-01", "2026-07-02"],
        "temperature_2m_max": [30.1, 28.0],
        "temperature_2m_min": [18.2, 17.5],
        "precipitation_probability_max": [10, 60],
        "weathercode": [0, 61],
    }
}


def _setup(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "bootstrap_token", "bootstrap-secret")
    client.post(
        "/v1/auth/bootstrap",
        json={
            "bootstrap_token": "bootstrap-secret",
            "instance_id": "default",
            "email": "admin@example.com",
            "name": "Admin",
            "password": "supersecret1",
        },
    )
    token = client.post(
        "/v1/auth/login", json={"email": "admin@example.com", "password": "supersecret1"}
    ).json()["access_token"]
    return {"Authorization": f"Bearer {token}", **INSTANCE}


def _mock_provider(monkeypatch):
    async def fake_fetch(lat, lng, days):
        return await weather_service._fetch_open_meteo.__wrapped__(lat, lng, days) if hasattr(
            weather_service._fetch_open_meteo, "__wrapped__"
        ) else _fake(lat, lng, days)

    async def _fake(lat, lng, days):
        data = {
            "lat": lat,
            "lng": lng,
            "days": [
                {
                    "date": d,
                    "temp_max": FAKE_DAILY["daily"]["temperature_2m_max"][i],
                    "temp_min": FAKE_DAILY["daily"]["temperature_2m_min"][i],
                    "precipitation_probability": FAKE_DAILY["daily"]["precipitation_probability_max"][i],
                    "weathercode": FAKE_DAILY["daily"]["weathercode"][i],
                    "description": weather_service.WMO_CODES.get(FAKE_DAILY["daily"]["weathercode"][i], "unknown"),
                }
                for i, d in enumerate(FAKE_DAILY["daily"]["time"][:days])
            ],
        }
        return data

    monkeypatch.setattr(weather_service, "_fetch_open_meteo", _fake)


def test_weather_plugin_registered(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    assert "weather" in plugins.PLUGINS
    listed = client.get("/v1/plugins", headers=headers).json()
    weather = next(p for p in listed if p["name"] == "weather")
    assert "weather_forecast" in weather["hooks"]


def test_forecast_endpoint_and_cache(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _mock_provider(monkeypatch)
    resp = client.get("/v1/weather/forecast", params={"lat": 41.9, "lng": 12.5, "days": 2}, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["days"][0]["date"] == "2026-07-01"
    assert data["days"][0]["description"] == "clear"
    assert data["days"][1]["description"] == "light rain"

    cached = client.get("/v1/weather/forecast", params={"lat": 41.9, "lng": 12.5, "days": 2}, headers=headers).json()
    assert cached["cached"] is True

    day = client.get("/v1/weather/day", params={"lat": 41.9, "lng": 12.5, "date": "2026-07-02"}, headers=headers).json()
    assert day["temp_max"] == 28.0
    assert day["precipitation_probability"] == 60

    hook = asyncio.run(plugins.call_hook("weather_forecast", 41.9, 12.5, "2026-07-01", instance_id="default"))
    assert hook["description"] == "clear"


def test_weather_disabled_hook_none(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _mock_provider(monkeypatch)
    client.post("/v1/plugins/weather/disable", headers=headers)
    hook = asyncio.run(plugins.call_hook("weather_forecast", 41.9, 12.5, "2026-07-01", instance_id="default"))
    assert hook is None


def test_forecast_for_trip(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _mock_provider(monkeypatch)
    trip = client.post(
        "/v1/trips",
        json={"title": "Rom", "start_date": "2026-07-01", "end_date": "2026-07-02"},
        headers=headers,
    ).json()
    client.post(
        "/v1/pois",
        json={
            "name": "Colosseum",
            "category": "sight",
            "country": "IT",
            "city": "Rom",
            "address": "Piazza del Colosseo",
            "latitude": 41.89,
            "longitude": 12.49,
            "trip_ids": [trip["id"]],
        },
        headers=headers,
    )
    resp = client.get(f"/v1/weather/for-trip/{trip['id']}", headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["poi"]["name"] == "Colosseum"
    assert data["forecast"]["lat"] == 41.89
    assert len(data["forecast"]["days"]) == 2


def test_forecast_for_trip_without_geo(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    trip = client.post("/v1/trips", json={"title": "Ohne Geo"}, headers=headers).json()
    resp = client.get(f"/v1/weather/for-trip/{trip['id']}", headers=headers)
    assert resp.status_code == 200
    assert resp.json()["forecast"] is None
