import json
import re
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from ...core import couch, plugins
from ...core.auth import User
from ...core.config import settings
from ...core.deps import get_instance_id, require_instance_role
from ...core.plugins import Plugin
from ...modules.trips.service import log_audit

router = APIRouter(prefix="/v1/i18n", tags=["i18n"])

LOCALE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z]{2,4})?$")

PACKS_DIR = Path(__file__).parent / "packs"
BASE_LOCALE = "en"


def load_builtin_packs() -> dict[str, dict]:
    packs = {}
    for file in sorted(PACKS_DIR.glob("*.json")):
        packs[file.stem] = json.loads(file.read_text(encoding="utf-8"))
    return packs


BUILTIN_PACKS = load_builtin_packs()


async def _instance_overrides(instance_id: str, locale: str) -> dict:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "langpack", "instance_id": instance_id, "locale": locale}
    )
    return docs[0].get("overrides", {}) if docs else {}


async def list_custom_packs(instance_id: str) -> dict[str, dict]:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "langpack_custom", "instance_id": instance_id}
    )
    return {d["locale"]: d for d in docs}


async def save_custom_pack(
    instance_id: str, locale: str, strings: dict, name: str = "", actor_id: str = ""
) -> dict:
    if not LOCALE_RE.match(locale):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid locale code (e.g. 'fr', 'pt-BR')")
    valid_strings = isinstance(strings, dict) and all(
        isinstance(k, str) and isinstance(v, str) for k, v in strings.items()
    )
    if not valid_strings:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="strings must be an object of string -> string"
        )
    doc = {
        "_id": f"langpack_custom:{instance_id}:{locale}",
        "type": "langpack_custom",
        "instance_id": instance_id,
        "locale": locale,
        "name": name or locale,
        "strings": strings,
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    if actor_id:
        await log_audit(
            instance_id, actor_id, "langpack.upload", doc["_id"], {"locale": locale, "keys": len(strings)}
        )
    return doc


async def delete_custom_pack(instance_id: str, locale: str, actor_id: str = "") -> bool:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "langpack_custom", "instance_id": instance_id, "locale": locale}
    )
    if not docs:
        return False
    await couch.db.delete_doc(settings.couchdb_db, docs[0]["_id"])
    if actor_id:
        await log_audit(instance_id, actor_id, "langpack.delete", docs[0]["_id"], {"locale": locale})
    return True


async def get_pack(locale: str, instance_id: str) -> dict:
    base = BUILTIN_PACKS.get(BASE_LOCALE, {})
    pack = dict(base)
    pack.update(BUILTIN_PACKS.get(locale, {}))
    custom = await list_custom_packs(instance_id)
    if locale in custom:
        pack.update(custom[locale].get("strings", {}))
    pack.update(await _instance_overrides(instance_id, locale))
    return pack


async def _require_enabled(instance_id: str):
    if not await plugins.is_enabled(instance_id, "languagepacks"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="languagepacks plugin disabled")


@router.get("/locales")
async def list_locales(instance_id: str = Depends(get_instance_id)):
    await _require_enabled(instance_id)
    custom = await list_custom_packs(instance_id)
    return {
        "base": BASE_LOCALE,
        "locales": sorted(set(BUILTIN_PACKS.keys()) | set(custom.keys())),
        "custom": sorted(custom.keys()),
    }


@router.post("/packs", status_code=201)
async def upload_pack(
    payload: dict,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
):
    await _require_enabled(instance_id)
    raw_locale = str(payload.get("locale", "")).strip()
    parts = raw_locale.split("-")
    locale = parts[0].lower() + (f"-{parts[1].upper()}" if len(parts) > 1 and parts[1] else "")
    if not locale:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="locale is required")
    strings = payload.get("strings", {})
    doc = await save_custom_pack(instance_id, locale, strings, str(payload.get("name", "")), _admin.id)
    return {"locale": doc["locale"], "name": doc["name"], "keys": len(doc["strings"])}


@router.delete("/packs/{locale}")
async def remove_pack(
    locale: str,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
):
    await _require_enabled(instance_id)
    if not await delete_custom_pack(instance_id, locale, _admin.id):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Custom pack not found")
    return {"deleted": locale}


@router.get("/{locale}")
async def get_locale_pack(locale: str, instance_id: str = Depends(get_instance_id)):
    await _require_enabled(instance_id)
    custom = await list_custom_packs(instance_id)
    if locale not in BUILTIN_PACKS and locale not in custom:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No pack for locale '{locale}'")
    return {"locale": locale, "base": BASE_LOCALE, "strings": await get_pack(locale, instance_id)}


@router.get("/{locale}/overrides")
async def get_overrides(
    locale: str,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
):
    return {"locale": locale, "overrides": await _instance_overrides(instance_id, locale)}


@router.put("/{locale}/overrides")
async def put_overrides(
    locale: str,
    payload: dict,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
):
    await _require_enabled(instance_id)
    doc = {
        "_id": f"langpack:{instance_id}:{locale}",
        "type": "langpack",
        "instance_id": instance_id,
        "locale": locale,
        "overrides": payload.get("overrides", {}),
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return {"locale": locale, "overrides": doc["overrides"]}


async def i18n_pack(locale: str, instance_id: str = "default") -> dict | None:
    if not await plugins.is_enabled(instance_id, "languagepacks"):
        return None
    return await get_pack(locale, instance_id)


plugin = Plugin(
    name="languagepacks",
    version="0.1.0",
    description="Language packs (builtin en/de + per-instance overrides). Hook: i18n_pack(locale)",
    router=router,
    default_settings={"default_locale": "en"},
    hooks={"i18n_pack": i18n_pack},
)
