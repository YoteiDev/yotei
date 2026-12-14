import json

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from fastapi.responses import Response

from ...core import couch
from ...core.auth import User
from ...core.config import settings
from ...core.deps import get_instance_id, require_instance_role
from . import service

router = APIRouter(prefix="/v1/admin", tags=["admin"])


@router.get("/settings")
async def get_settings(
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "instance_settings", "instance_id": instance_id}
    )
    return {"instance_id": instance_id, "settings": docs[0].get("settings", {}) if docs else {}}


@router.put("/settings")
async def put_settings(
    payload: dict,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "instance_settings", "instance_id": instance_id}
    )
    doc = docs[0] if docs else {
        "_id": f"instance_settings:{instance_id}",
        "type": "instance_settings",
        "instance_id": instance_id,
    }
    doc["settings"] = {**doc.get("settings", {}), **payload.get("settings", {})}
    await couch.db.put_doc(settings.couchdb_db, doc)
    return {"instance_id": instance_id, "settings": doc["settings"]}


@router.get("/audit")
async def list_audit(
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
    limit: int = 100,
    offset: int = 0,
) -> dict:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "audit_log", "instance_id": instance_id}
    )
    docs.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    return {"total": len(docs), "items": docs[offset : offset + limit]}


@router.get("/export")
async def export(
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> Response:
    payload = await service.export_instance(instance_id)
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": f'attachment; filename="yotei-export-{instance_id}.json"'},
    )


@router.post("/import")
async def import_data(
    file: UploadFile,
    mode: str = "merge",
    instance_id: str = Depends(get_instance_id),
    admin: User = Depends(require_instance_role("admin")),
) -> dict:
    content = await file.read()
    try:
        payload = json.loads(content.decode())
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON")
    return await service.import_instance(instance_id, payload, mode, admin)


@router.post("/backups", status_code=201)
async def create_backup(
    instance_id: str = Depends(get_instance_id),
    admin: User = Depends(require_instance_role("admin")),
) -> dict:
    return await service.create_backup(instance_id, admin)


@router.get("/backups")
async def list_backups(
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> list[dict]:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "backup", "instance_id": instance_id})
    docs.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    return docs


@router.post("/backups/{backup_id}/restore")
async def restore_backup(
    backup_id: str,
    mode: str = "replace",
    instance_id: str = Depends(get_instance_id),
    admin: User = Depends(require_instance_role("admin")),
) -> dict:
    return await service.restore_backup(instance_id, backup_id, mode, admin)
