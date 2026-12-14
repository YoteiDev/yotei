from fastapi import APIRouter, Depends

from ...core.deps import get_instance_id

router = APIRouter(prefix="/v1/admin", tags=["admin"])


@router.get("/settings")
async def get_settings(instance_id: str = Depends(get_instance_id)) -> dict:
    return {"instance_id": instance_id, "settings": {}}
