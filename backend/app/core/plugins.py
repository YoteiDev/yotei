import importlib
import pkgutil

from fastapi import APIRouter, FastAPI


class Plugin:
    name: str = ""
    router: APIRouter | None = None


def load_plugins(app: FastAPI) -> list[str]:
    loaded: list[str] = []
    import app.plugins_impl as plugins_pkg

    for info in pkgutil.iter_modules(plugins_pkg.__path__):
        module = importlib.import_module(f"app.plugins_impl.{info.name}")
        plugin = getattr(module, "plugin", None)
        if plugin is None:
            continue
        if plugin.router is not None:
            app.include_router(plugin.router)
        loaded.append(plugin.name or info.name)
    return loaded
