from datetime import datetime, timezone

import httpx

from ...core import couch, plugins
from ...core.config import settings

FRANKFURTER = "https://api.frankfurter.app/latest"


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


async def _cached_rates(base: str, instance_id: str) -> dict | None:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "fx_rates", "instance_id": instance_id, "base": base}
    )
    if not docs:
        return None
    doc = docs[0]
    psettings = await plugins.get_settings(instance_id, "fx")
    ttl = int(psettings.get("cache_ttl_seconds", 3600))
    fetched = datetime.fromisoformat(doc["fetched_at"])
    age = (datetime.now(timezone.utc) - fetched).total_seconds()
    if age > ttl:
        return None
    return doc["rates"]


async def _fetch_frankfurter(base: str) -> dict:
    async with httpx.AsyncClient(timeout=15.0) as http:
        resp = await http.get(FRANKFURTER, params={"from": base})
        resp.raise_for_status()
        return resp.json()["rates"]


async def refresh_rates(instance_id: str, base: str = "EUR") -> dict:
    psettings = await plugins.get_settings(instance_id, "fx")
    provider = psettings.get("provider", "frankfurter")
    if provider == "manual":
        rates = psettings.get("rates", {})
    else:
        rates = await _fetch_frankfurter(base)
    doc = {
        "_id": f"fx_rates:{instance_id}:{base}",
        "type": "fx_rates",
        "instance_id": instance_id,
        "base": base,
        "rates": rates,
        "fetched_at": utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return {"base": base, "rates": rates, "provider": provider}


async def get_rates(base: str, instance_id: str) -> dict:
    cached = await _cached_rates(base, instance_id)
    if cached is not None:
        return {"base": base, "rates": cached, "cached": True}
    return await refresh_rates(instance_id, base)


async def rate(from_currency: str, to_currency: str, instance_id: str) -> float | None:
    if from_currency == to_currency:
        return 1.0
    psettings = await plugins.get_settings(instance_id, "fx")
    base = psettings.get("base_currency", "EUR")
    data = await get_rates(base, instance_id)
    rates = data["rates"]
    if from_currency == base and to_currency in rates:
        return float(rates[to_currency])
    if to_currency == base and from_currency in rates:
        return 1.0 / float(rates[from_currency])
    if from_currency in rates and to_currency in rates:
        return float(rates[to_currency]) / float(rates[from_currency])
    return None


async def convert(amount: int, from_currency: str, to_currency: str, instance_id: str) -> int | None:
    r = await rate(from_currency, to_currency, instance_id)
    if r is None:
        return None
    return round(amount * r)
