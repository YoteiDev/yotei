from datetime import datetime, timezone

from ...core import couch, plugins
from ...core.config import settings

STARTED_AT = datetime.now(timezone.utc)


async def public_status() -> dict:
    couchdb_ok = False
    try:
        async with couch.db.client() as http:
            resp = await http.get("/_up", timeout=5.0)
            couchdb_ok = resp.status_code == 200
    except Exception:
        couchdb_ok = False
    instance = settings.default_instance
    plugin_list = [
        {"name": name, "enabled": await plugins.is_enabled(instance, name)}
        for name, p in plugins.PLUGINS.items()
    ]
    return {
        "service": settings.app_name,
        "status": "ok" if couchdb_ok else "degraded",
        "version": "0.1.0-alpha",
        "time": datetime.now(timezone.utc).isoformat(),
        "uptime_seconds": int((datetime.now(timezone.utc) - STARTED_AT).total_seconds()),
        "components": {
            "api": "ok",
            "couchdb": "ok" if couchdb_ok else "unavailable",
            "storage": settings.storage_backend,
        },
        "plugins": plugin_list,
    }
