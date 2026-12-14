from datetime import datetime, timezone

import httpx

from ...core import couch, plugins
from ...core.config import settings


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _settings(instance_id: str) -> dict:
    return await plugins.get_settings(instance_id, "maps")


async def _get(http: httpx.AsyncClient, url: str, params: dict, headers: dict) -> dict:
    resp = await http.get(url, params=params, headers=headers)
    resp.raise_for_status()
    return resp.json()


async def _nominatim_search(q: str, limit: int, psettings: dict) -> list[dict]:
    base = psettings.get("base_url", "https://nominatim.openstreetmap.org").rstrip("/")
    headers = {"User-Agent": psettings.get("user_agent", "Yotei/0.1")}
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as http:
        data = await _get(
            http,
            f"{base}/search",
            {"q": q, "format": "jsonv2", "limit": limit, "addressdetails": 1},
            headers,
        )
    results = []
    for r in data:
        addr = r.get("address", {})
        results.append(
            {
                "label": r.get("display_name"),
                "lat": float(r["lat"]),
                "lng": float(r["lon"]),
                "country": addr.get("country"),
                "country_code": addr.get("country_code"),
                "city": addr.get("city") or addr.get("town") or addr.get("village"),
                "postcode": addr.get("postcode"),
                "street": addr.get("road"),
                "house_number": addr.get("house_number"),
                "type": r.get("type"),
            }
        )
    return results


async def _google_search(q: str, limit: int, psettings: dict) -> list[dict]:
    key = psettings.get("api_key", "")
    async with httpx.AsyncClient(timeout=15.0) as http:
        data = await _get(
            http,
            "https://maps.googleapis.com/maps/api/place/autocomplete/json",
            {"input": q, "key": key, "language": "de"},
            {},
        )
    results = []
    for p in data.get("predictions", [])[:limit]:
        results.append({"label": p.get("description"), "place_id": p.get("place_id")})
    return results


async def _cached(key: str, instance_id: str):
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "maps_cache", "instance_id": instance_id, "key": key}
    )
    if not docs:
        return None
    doc = docs[0]
    psettings = await _settings(instance_id)
    ttl = int(psettings.get("cache_ttl_seconds", 86400))
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(doc["fetched_at"])).total_seconds()
    if age > ttl:
        return None
    return doc["data"]


async def _store_cache(key: str, data, instance_id: str):
    await couch.db.put_doc(
        settings.couchdb_db,
        {
            "_id": f"maps_cache:{instance_id}:{key}",
            "type": "maps_cache",
            "instance_id": instance_id,
            "key": key,
            "data": data,
            "fetched_at": utcnow(),
        },
    )


async def search(q: str, limit: int, instance_id: str) -> dict:
    psettings = await _settings(instance_id)
    provider = psettings.get("provider", "nominatim")
    key = f"search:{provider}:{q.lower().strip()}:{limit}"
    cached = await _cached(key, instance_id)
    if cached is not None:
        return {"query": q, "provider": provider, "results": cached, "cached": True}
    if provider == "google":
        results = await _google_search(q, limit, psettings)
    else:
        results = await _nominatim_search(q, limit, psettings)
    await _store_cache(key, results, instance_id)
    return {"query": q, "provider": provider, "results": results}


async def reverse(lat: float, lng: float, instance_id: str) -> dict:
    psettings = await _settings(instance_id)
    provider = psettings.get("provider", "nominatim")
    if provider == "google":
        key = psettings.get("api_key", "")
        async with httpx.AsyncClient(timeout=15.0) as http:
            data = await _get(
                http,
                "https://maps.googleapis.com/maps/api/geocode/json",
                {"latlng": f"{lat},{lng}", "key": key},
                {},
            )
        if not data.get("results"):
            return {"lat": lat, "lng": lng, "address": None}
        return {"lat": lat, "lng": lng, "address": data["results"][0].get("formatted_address")}
    base = psettings.get("base_url", "https://nominatim.openstreetmap.org").rstrip("/")
    headers = {"User-Agent": psettings.get("user_agent", "Yotei/0.1")}
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True) as http:
        data = await _get(
            http,
            f"{base}/reverse",
            {"lat": lat, "lon": lng, "format": "jsonv2", "addressdetails": 1},
            headers,
        )
    addr = data.get("address", {})
    return {
        "lat": lat,
        "lng": lng,
        "label": data.get("display_name"),
        "country": addr.get("country"),
        "city": addr.get("city") or addr.get("town") or addr.get("village"),
        "postcode": addr.get("postcode"),
        "street": addr.get("road"),
        "house_number": addr.get("house_number"),
    }
