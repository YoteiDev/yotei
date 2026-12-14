import json
import secrets
from datetime import datetime, timezone

from fastapi import HTTPException, status

from ...core import couch
from ...core.auth import User
from ...core.config import settings

SENSITIVE_FIELDS = {"password_hash", "token_hash"}
SENSITIVE_TYPES = {"password_reset"}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def sanitize_doc(doc: dict) -> dict:
    clean = {k: v for k, v in doc.items() if k not in ("_rev",) and k not in SENSITIVE_FIELDS}
    return clean


async def export_instance(instance_id: str) -> dict:
    all_docs = await couch.db.find_docs(settings.couchdb_db, {})
    docs = [
        sanitize_doc(d)
        for d in all_docs
        if d.get("type") not in SENSITIVE_TYPES
        and (d.get("instance_id") == instance_id or d.get("type") == "user")
    ]
    return {
        "app": "yotei",
        "kind": "instance_export",
        "instance_id": instance_id,
        "exported_at": utcnow(),
        "doc_count": len(docs),
        "docs": docs,
    }


async def import_instance(instance_id: str, payload: dict, mode: str, actor: User) -> dict:
    if payload.get("kind") != "instance_export":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Not a yotei instance export")
    if mode not in ("replace", "merge"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="mode must be replace|merge")
    docs = payload.get("docs", [])
    if mode == "replace":
        existing = await couch.db.find_docs(settings.couchdb_db, {"instance_id": instance_id})
        for d in existing:
            if d.get("type") in SENSITIVE_TYPES:
                continue
            await couch.db.delete_doc(settings.couchdb_db, d["_id"])
    imported = 0
    skipped = 0
    for d in docs:
        d = dict(d)
        d.pop("_rev", None)
        d["instance_id"] = instance_id
        doc_id = d.get("_id")
        if mode == "merge" and doc_id:
            existing = await couch.db.find_docs(settings.couchdb_db, {"_id": doc_id})
            if existing:
                skipped += 1
                continue
        if not doc_id or doc_id.split(":", 1)[0] in ("user", "membership"):
            prefix = doc_id.split(":", 1)[0] if doc_id else "doc"
            d["_id"] = f"{prefix}:{secrets.token_hex(8)}"
        await couch.db.put_doc(settings.couchdb_db, d)
        imported += 1
    from ..trips import service as trips_service

    await trips_service.log_audit(
        instance_id, actor.id, "instance.imported", instance_id,
        {"mode": mode, "imported": imported, "skipped": skipped},
    )
    return {"mode": mode, "imported": imported, "skipped": skipped}


async def create_backup(instance_id: str, actor: User) -> dict:
    from ...core.storage import get_storage

    export = await export_instance(instance_id)
    backup_id = secrets.token_hex(8)
    key = f"{instance_id}/backups/{backup_id}.json"
    storage = get_storage()
    await storage.put(key, json.dumps(export).encode(), "application/json")
    doc = {
        "_id": f"backup:{backup_id}",
        "type": "backup",
        "instance_id": instance_id,
        "storage_key": key,
        "url": storage.url(key),
        "doc_count": export["doc_count"],
        "created_by": actor.id,
        "created_at": utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    from ..trips import service as trips_service

    await trips_service.log_audit(
        instance_id, actor.id, "backup.created", backup_id, {"doc_count": export["doc_count"]}
    )
    return doc


async def restore_backup(instance_id: str, backup_id: str, mode: str, actor: User) -> dict:
    from ...core.storage import get_storage

    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "backup", "_id": f"backup:{backup_id}"})
    if not docs or docs[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Backup not found")
    content = await get_storage().get(docs[0]["storage_key"])
    payload = json.loads(content.decode())
    return await import_instance(instance_id, payload, mode, actor)
