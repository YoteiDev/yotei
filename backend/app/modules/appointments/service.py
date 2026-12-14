import secrets

from fastapi import HTTPException, status

from ...core import couch
from ...core.auth import User
from ...core.config import settings
from ..trips import service as trips_service


async def require_trip_editor(trip_id: str, user: User, instance_id: str) -> dict:
    trip = await trips_service.get_trip_or_404(trip_id, instance_id)
    role = await trips_service.trip_role(user, trip)
    if not trips_service.can_edit_trip(role, user, instance_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Trip editor role required")
    return trip


async def create_appointment_doc(
    instance_id: str,
    trip_id: str | None,
    title: str,
    start: str,
    kind: str,
    created_by: str,
    end: str | None = None,
    location: str | None = None,
    ref_type: str | None = None,
    ref_id: str | None = None,
    notes: str | None = None,
) -> dict:
    doc = {
        "_id": f"appointment:{secrets.token_hex(8)}",
        "type": "appointment",
        "instance_id": instance_id,
        "trip_id": trip_id,
        "title": title,
        "start": start,
        "end": end,
        "location": location,
        "kind": kind,
        "ref_type": ref_type,
        "ref_id": ref_id,
        "notes": notes,
        "done": False,
        "created_by": created_by,
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return doc
