import importlib
import pkgutil
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI

from . import couch
from .config import settings

Hook = Callable[..., Awaitable[object]]


class Plugin:
    def __init__(
        self,
        name: str = "",
        version: str = "0.1.0",
        description: str = "",
        router: APIRouter | None = None,
        default_settings: dict | None = None,
        hooks: dict[str, Hook] | None = None,
    ):
        self.name = name
        self.version = version
        self.description = description
        self.router = router
        self.default_settings = default_settings or {}
        self.hooks = hooks or {}


PLUGINS: dict[str, Plugin] = {}


def load_plugins(app: FastAPI) -> list[str]:
    loaded: list[str] = []
    import app.plugins_impl as plugins_pkg

    for info in pkgutil.iter_modules(plugins_pkg.__path__):
        module = importlib.import_module(f"app.plugins_impl.{info.name}")
        plugin = getattr(module, "plugin", None)
        if plugin is None:
            continue
        PLUGINS[plugin.name or info.name] = plugin
        if plugin.router is not None:
            app.include_router(plugin.router)
        loaded.append(plugin.name or info.name)
    return loaded


def get_plugin(name: str) -> Plugin | None:
    return PLUGINS.get(name)


async def is_enabled(instance_id: str, name: str) -> bool:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "plugin_settings", "instance_id": instance_id, "plugin": name}
    )
    if docs:
        return docs[0].get("enabled", True)
    plugin = get_plugin(name)
    return True if plugin is None else True


async def get_settings(instance_id: str, name: str) -> dict:
    plugin = get_plugin(name)
    merged = dict(plugin.default_settings) if plugin else {}
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "plugin_settings", "instance_id": instance_id, "plugin": name}
    )
    if docs and docs[0].get("settings"):
        merged.update(docs[0]["settings"])
    return merged


async def save_plugin_config(instance_id: str, name: str, enabled: bool | None, plugin_settings: dict | None) -> dict:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "plugin_settings", "instance_id": instance_id, "plugin": name}
    )
    doc = docs[0] if docs else {
        "_id": f"plugin_settings:{instance_id}:{name}",
        "type": "plugin_settings",
        "instance_id": instance_id,
        "plugin": name,
    }
    if enabled is not None:
        doc["enabled"] = enabled
    if plugin_settings is not None:
        doc["settings"] = {**doc.get("settings", {}), **plugin_settings}
    await couch.db.put_doc(settings.couchdb_db, doc)
    return doc


async def call_hook(hook: str, *args, instance_id: str = "") -> object | None:
    for plugin in PLUGINS.values():
        fn = plugin.hooks.get(hook)
        if fn is None:
            continue
        if instance_id and not await is_enabled(instance_id, plugin.name):
            continue
        return await fn(*args, instance_id=instance_id)
    return None
