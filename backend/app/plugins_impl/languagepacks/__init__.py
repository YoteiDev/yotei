import json
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from ...core import couch, plugins
from ...core.auth import User
from ...core.config import settings
from ...core.deps import get_instance_id, require_instance_role
from ...core.plugins import Plugin

router = APIRouter(prefix="/v1/i18n", tags=["i18n"])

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


async def get_pack(locale: str, instance_id: str) -> dict:
    base = BUILTIN_PACKS.get(BASE_LOCALE, {})
    pack = dict(base)
    pack.update(BUILTIN_PACKS.get(locale, {}))
    pack.update(await _instance_overrides(instance_id, locale))
    return pack


async def _require_enabled(instance_id: str):
    if not await plugins.is_enabled(instance_id, "languagepacks"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="languagepacks plugin disabled")


@router.get("/locales")
async def list_locales(instance_id: str = Depends(get_instance_id)):
    await _require_enabled(instance_id)
    return {"base": BASE_LOCALE, "locales": sorted(BUILTIN_PACKS.keys())}


@router.get("/{locale}")
async def get_locale_pack(locale: str, instance_id: str = Depends(get_instance_id)):
    await _require_enabled(instance_id)
    if locale not in BUILTIN_PACKS and locale != BASE_LOCALE:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"No builtin pack for locale '{locale}'")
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
