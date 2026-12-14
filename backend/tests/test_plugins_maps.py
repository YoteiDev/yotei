import asyncio

from fastapi.testclient import TestClient

from app.core import plugins
from app.core.config import settings
from app.main import app
from app.plugins_impl.maps import service as maps_service

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}

NOMINATIM_SEARCH = [
    {
        "display_name": "Colosseo, Piazza del Colosseo, Roma, Italia",
        "lat": "41.8902",
        "lon": "12.4922",
        "type": "attraction",
        "address": {"country": "Italia", "country_code": "it", "city": "Roma", "road": "Piazza del Colosseo"},
    }
]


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


def _mock_nominatim(monkeypatch):
    async def fake_get(http, url, params, headers):
        if "/search" in url:
            return NOMINATIM_SEARCH
        return {
            "display_name": "Piazza del Colosseo, Roma, Italia",
            "address": {"country": "Italia", "city": "Roma", "road": "Piazza del Colosseo"},
        }

    monkeypatch.setattr(maps_service, "_get", fake_get)


def test_maps_plugin_registered(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    assert "maps" in plugins.PLUGINS
    listed = client.get("/v1/plugins", headers=headers).json()
    maps = next(p for p in listed if p["name"] == "maps")
    assert "maps_search" in maps["hooks"]


def test_search_and_cache(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _mock_nominatim(monkeypatch)
    resp = client.get("/v1/maps/search", params={"q": "Colosseo Rom"}, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["provider"] == "nominatim"
    r = data["results"][0]
    assert r["city"] == "Roma"
    assert r["country"] == "Italia"
    assert r["lat"] == 41.8902

    cached = client.get("/v1/maps/search", params={"q": "Colosseo Rom"}, headers=headers).json()
    assert cached["cached"] is True

    hook = asyncio.run(plugins.call_hook("maps_search", "Colosseo Rom", instance_id="default"))
    assert hook["results"][0]["city"] == "Roma"


def test_reverse_geocode(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _mock_nominatim(monkeypatch)
    resp = client.get("/v1/maps/reverse", params={"lat": 41.89, "lng": 12.49}, headers=headers)
    assert resp.status_code == 200
    data = resp.json()
    assert data["city"] == "Roma"
    assert data["street"] == "Piazza del Colosseo"


def test_create_poi_from_search(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _mock_nominatim(monkeypatch)
    trip = client.post("/v1/trips", json={"title": "Rom"}, headers=headers).json()
    search = client.get("/v1/maps/search", params={"q": "Colosseo"}, headers=headers).json()["results"][0]
    resp = client.post(
        "/v1/maps/poi",
        json={**search, "name": "Colosseo", "category": "sight", "trip_ids": [trip["id"]]},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    poi = resp.json()
    assert poi["country"] == "Italia"
    assert poi["city"] == "Roma"
    assert poi["latitude"] == 41.8902
    assert poi["trip_ids"] == [trip["id"]]

    listed = client.get("/v1/pois", params={"trip_id": trip["id"]}, headers=headers).json()
    assert len(listed) == 1


def test_maps_disabled_hook_none(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    client.post("/v1/plugins/maps/disable", headers=headers)
    hook = asyncio.run(plugins.call_hook("maps_search", "x", instance_id="default"))
    assert hook is None
