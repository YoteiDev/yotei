from fastapi import APIRouter, Depends, HTTPException, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ..trips import service as trips_service
from . import service
from .schemas import Appointment, AppointmentCreate, AppointmentKind, AppointmentUpdate

router = APIRouter(prefix="/v1", tags=["appointments"])


async def get_appointment_or_404(appointment_id: str, instance_id: str) -> dict:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "appointment", "_id": appointment_id})
    if not docs or docs[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Appointment not found")
    return docs[0]


@router.post("/trips/{trip_id}/appointments", response_model=Appointment, status_code=201)
async def create_appointment(
    trip_id: str,
    payload: AppointmentCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Appointment:
    trip = await service.require_trip_editor(trip_id, user, instance_id)
    trips_service.ensure_writable(trip)
    doc = await service.create_appointment_doc(
        instance_id,
        trip["_id"],
        payload.title,
        payload.start,
        payload.kind.value,
        user.id,
        end=payload.end,
        location=payload.location,
        ref_type=payload.ref_type,
        ref_id=payload.ref_id,
        notes=payload.notes,
    )
    await trips_service.log_audit(instance_id, user.id, "appointment.created", doc["_id"], {"title": payload.title})
    return Appointment(**trips_service.doc_to_model(doc, Appointment))


@router.get("/trips/{trip_id}/appointments", response_model=list[Appointment])
async def list_trip_appointments(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    frm: str | None = None,
    to: str | None = None,
    kind: AppointmentKind | None = None,
    user: User = Depends(get_current_user),
) -> list[Appointment]:
    await trips_service.get_trip_or_404(trip_id, instance_id)
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "appointment", "trip_id": trip_id})
    return _filtered_sorted(docs, frm, to, kind)


@router.get("/appointments", response_model=list[Appointment])
async def list_all_appointments(
    instance_id: str = Depends(get_instance_id),
    frm: str | None = None,
    to: str | None = None,
    kind: AppointmentKind | None = None,
    user: User = Depends(get_current_user),
) -> list[Appointment]:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "appointment", "instance_id": instance_id})
    return _filtered_sorted(docs, frm, to, kind)


def _filtered_sorted(
    docs: list[dict], frm: str | None, to: str | None, kind: AppointmentKind | None
) -> list[Appointment]:
    if frm:
        docs = [d for d in docs if d.get("start", "") >= frm]
    if to:
        docs = [d for d in docs if d.get("start", "") <= to]
    if kind:
        docs = [d for d in docs if d.get("kind") == kind.value]
    docs.sort(key=lambda d: d.get("start", ""))
    return [Appointment(**trips_service.doc_to_model(d, Appointment)) for d in docs]


@router.patch("/appointments/{appointment_id}", response_model=Appointment)
async def update_appointment(
    appointment_id: str,
    payload: AppointmentUpdate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Appointment:
    doc = await get_appointment_or_404(appointment_id, instance_id)
    if doc.get("trip_id"):
        trip = await service.require_trip_editor(doc["trip_id"], user, instance_id)
        trips_service.ensure_writable(trip)
    for field, value in payload.model_dump(exclude_none=True).items():
        doc[field] = value
    await couch.db.put_doc(settings.couchdb_db, doc)
    return Appointment(**trips_service.doc_to_model(doc, Appointment))


@router.delete("/appointments/{appointment_id}", status_code=204)
async def delete_appointment(
    appointment_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> None:
    doc = await get_appointment_or_404(appointment_id, instance_id)
    if doc.get("trip_id"):
        trip = await service.require_trip_editor(doc["trip_id"], user, instance_id)
        trips_service.ensure_writable(trip)
    await couch.db.delete_doc(settings.couchdb_db, appointment_id)
