from fastapi import APIRouter, Depends

from ...core import plugins
from ...core.auth import User, get_current_user
from ...core.deps import get_instance_id, require_instance_role

router = APIRouter(prefix="/v1/plugins", tags=["plugins"])


@router.get("")
async def list_plugins(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> list[dict]:
    result = []
    for name, plugin in plugins.PLUGINS.items():
        enabled = await plugins.is_enabled(instance_id, name)
        psettings = await plugins.get_settings(instance_id, name)
        result.append(
            {
                "name": name,
                "version": plugin.version,
                "description": plugin.description,
                "enabled": enabled,
                "settings": psettings,
                "hooks": sorted(plugin.hooks.keys()),
            }
        )
    return result


@router.put("/{name}/settings")
async def update_plugin_settings(
    name: str,
    payload: dict,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    if plugins.get_plugin(name) is None:
        from fastapi import HTTPException, status

        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plugin not found")
    doc = await plugins.save_plugin_config(instance_id, name, None, payload.get("settings", {}))
    return {"plugin": name, "settings": doc.get("settings", {}), "enabled": doc.get("enabled", True)}


@router.post("/{name}/enable")
async def enable_plugin(
    name: str,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    doc = await plugins.save_plugin_config(instance_id, name, True, None)
    return {"plugin": name, "enabled": doc.get("enabled", True)}


@router.post("/{name}/disable")
async def disable_plugin(
    name: str,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    doc = await plugins.save_plugin_config(instance_id, name, False, None)
    return {"plugin": name, "enabled": doc.get("enabled", False)}
