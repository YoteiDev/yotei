import secrets

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ...core.storage import get_storage
from ..trips import service as trips_service
from .schemas import Media, MediaKind

router = APIRouter(prefix="/v1", tags=["media"])

ALLOWED_KINDS = {
    "photo": ("image/jpeg", "image/png", "image/webp", "image/heic"),
    "video": ("video/mp4", "video/quicktime", "video/webm"),
}


@router.post("/trips/{trip_id}/media", response_model=Media, status_code=201)
async def upload_media(
    trip_id: str,
    kind: MediaKind,
    file: UploadFile,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
    poi_id: str | None = None,
) -> Media:
    trip = await trips_service.get_trip_or_404(trip_id, instance_id)
    role = await trips_service.trip_role(user, trip)
    if role is None and user.roles.get(instance_id) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Must be a trip participant")
    content_type = file.content_type or "application/octet-stream"
    if content_type not in ALLOWED_KINDS[kind.value]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported content type {content_type} for kind {kind.value}",
        )
    content = await file.read()
    key = f"{instance_id}/{trip_id}/{secrets.token_hex(8)}-{file.filename or 'file'}"
    storage = get_storage()
    await storage.put(key, content, content_type)
    media = {
        "_id": f"media:{secrets.token_hex(8)}",
        "type": "media",
        "instance_id": instance_id,
        "trip_id": trip["_id"],
        "kind": kind.value,
        "filename": file.filename or "file",
        "storage_key": key,
        "content_type": content_type,
        "size": len(content),
        "url": storage.url(key),
        "uploaded_by": user.id,
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, media)
    if poi_id:
        pois = await couch.db.find_docs(settings.couchdb_db, {"type": "poi", "_id": poi_id})
        if pois and pois[0].get("instance_id") == instance_id:
            photos = list(pois[0].get("photos") or [])
            photos.append(media["_id"])
            pois[0]["photos"] = photos
            await couch.db.put_doc(settings.couchdb_db, pois[0])
    await trips_service.log_audit(instance_id, user.id, "media.uploaded", media["_id"], {"kind": kind.value})
    return Media(**trips_service.doc_to_model(media, Media))


@router.get("/trips/{trip_id}/media", response_model=list[Media])
async def list_media(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
    kind: MediaKind | None = None,
) -> list[Media]:
    trip = await trips_service.get_trip_or_404(trip_id, instance_id)
    role = await trips_service.trip_role(user, trip)
    if role is None and user.roles.get(instance_id) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Must be a trip participant")
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "media", "trip_id": trip["_id"]})
    if kind:
        docs = [d for d in docs if d.get("kind") == kind.value]
    return [Media(**trips_service.doc_to_model(d, Media)) for d in docs]


@router.delete("/media/{media_id}", status_code=204)
async def delete_media(
    media_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> None:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "media", "_id": media_id})
    if not docs or docs[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Media not found")
    trip = await trips_service.get_trip_or_404(docs[0]["trip_id"], instance_id)
    role = await trips_service.trip_role(user, trip)
    if not trips_service.can_edit_trip(role, user, instance_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Trip editor role required")
    await get_storage().delete(docs[0]["storage_key"])
    await couch.db.delete_doc(settings.couchdb_db, media_id)
