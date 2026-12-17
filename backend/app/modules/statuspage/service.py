from datetime import datetime, timezone
from importlib.metadata import PackageNotFoundError
from importlib.metadata import version as pkg_version

from ...core import couch, plugins
from ...core.config import settings
from ...core.mail import mail_configured

STARTED_AT = datetime.now(timezone.utc)


def backend_version() -> str:
    try:
        return pkg_version("yotei-backend")
    except PackageNotFoundError:
        return "0.0.0-unknown"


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
    users = await couch.db.find_docs(settings.couchdb_db, {"type": "user"})
    admins = await couch.db.find_docs(
        settings.couchdb_db, {"type": "membership", "instance_id": instance, "role": "admin"}
    )
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance})
    steps = [
        {"key": "admin", "label": "Admin angelegt", "done": bool(admins)},
        {"key": "smtp", "label": "E-Mail (SMTP) konfiguriert", "done": mail_configured()},
        {"key": "oidc", "label": "SSO (OIDC) konfiguriert", "done": settings.oidc_enabled},
        {"key": "webauthn", "label": "Passkeys-RP konfiguriert",
         "done": settings.webauthn_rp_id not in ("", "localhost")},
        {"key": "trip", "label": "Erste Reise angelegt", "done": bool(trips)},
        {"key": "users", "label": "Weitere Nutzer eingeladen", "done": len(users) > max(len(admins), 1)},
    ]
    done_count = sum(1 for st in steps if st["done"])
    progress = {
        "steps": steps,
        "done": done_count,
        "total": len(steps),
        "percent": round(100 * done_count / len(steps)),
    }
    return {
        "service": settings.app_name,
        "setup_progress": progress,
        "status": "ok" if couchdb_ok else "degraded",
        "version": backend_version(),
        "min_app_version": settings.min_app_version,
        "time": datetime.now(timezone.utc).isoformat(),
        "uptime_seconds": int((datetime.now(timezone.utc) - STARTED_AT).total_seconds()),
        "components": {
            "api": "ok",
            "couchdb": "ok" if couchdb_ok else "unavailable",
            "storage": settings.storage_backend,
        },
        "plugins": plugin_list,
    }
