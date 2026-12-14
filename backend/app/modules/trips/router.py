import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from . import service
from .schemas import (
    Participant,
    ParticipantAdd,
    ParticipantUpdate,
    PhaseChange,
    PhaseSuggestion,
    Trip,
    TripCreate,
    TripPhase,
    TripUpdate,
)

router = APIRouter(prefix="/v1/trips", tags=["trips"])


async def require_trip_editor(
    trip_id: str,
    user: User = Depends(get_current_user),
    instance_id: str = Depends(get_instance_id),
) -> dict:
    trip = await service.get_trip_or_404(trip_id, instance_id)
    role = await service.trip_role(user, trip)
    if not service.can_edit_trip(role, user, instance_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Trip editor role required")
    return trip


@router.post("", response_model=Trip, status_code=201)
async def create_trip(
    payload: TripCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Trip:
    if user.roles.get(instance_id) not in ("admin", "trip_creator"):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Requires admin or trip_creator role")
    trip = Trip(
        id=f"trip:{uuid.uuid4()}",
        instance_id=instance_id,
        title=payload.title,
        description=payload.description,
        labels=payload.labels,
        start_date=payload.start_date,
        end_date=payload.end_date,
        phase=TripPhase.PLANNING,
    )
    doc = {"_id": trip.id, **trip.model_dump(), "owner_id": user.id, "created_at": service.utcnow()}
    await couch.db.put_doc(settings.couchdb_db, doc)
    await service.add_participant(instance_id, trip.id, user.id, "owner", 1.0)
    await service.log_audit(instance_id, user.id, "trip.created", trip.id, {"title": payload.title})
    return trip


@router.get("", response_model=list[Trip])
async def list_trips(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
    phase: TripPhase | None = None,
) -> list[Trip]:
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance_id})
    if phase:
        trips = [t for t in trips if t.get("phase") == phase.value]
    return [Trip(**service.doc_to_model(t, Trip)) for t in trips]


@router.get("/labels")
async def list_trip_labels(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance_id})
    labels = sorted({label for t in trips for label in (t.get("labels") or [])})
    return {"labels": labels}


@router.get("/active", response_model=dict)
async def get_active_trip(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    trip = await service.active_trip(instance_id, date.today())
    if not trip:
        return {"trip": None}
    return {"trip": Trip(**service.doc_to_model(trip, Trip))}


@router.get("/{trip_id}/overview")
async def get_trip_overview(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    overview = await service.trip_overview(instance_id, trip_id, date.today())
    return {
        "trip": Trip(**service.doc_to_model(overview["trip"], Trip)),
        "phase_suggestion": overview["phase_suggestion"],
        "participants": overview["participants"],
        "counts": overview["counts"],
    }


@router.get("/{trip_id}", response_model=Trip)
async def get_trip(trip_id: str, instance_id: str = Depends(get_instance_id)) -> Trip:
    trip = await service.get_trip_or_404(trip_id, instance_id)
    return Trip(**service.doc_to_model(trip, Trip))


@router.patch("/{trip_id}", response_model=Trip)
async def update_trip(
    trip_id: str,
    payload: TripUpdate,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
) -> Trip:
    service.ensure_writable(trip)
    for field in ("title", "description", "labels", "start_date", "end_date"):
        value = getattr(payload, field)
        if value is not None:
            trip[field] = value
    trip["updated_at"] = service.utcnow()
    await couch.db.put_doc(settings.couchdb_db, trip)
    await service.log_audit(
        trip["instance_id"], user.id, "trip.updated", trip_id, payload.model_dump(exclude_none=True)
    )
    return Trip(**service.doc_to_model(trip, Trip))


@router.delete("/{trip_id}", status_code=204)
async def delete_trip(
    trip_id: str,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
) -> None:
    service.ensure_writable(trip)
    await couch.db.delete_doc(settings.couchdb_db, trip_id)
    await service.log_audit(trip["instance_id"], user.id, "trip.deleted", trip_id, {})


@router.get("/{trip_id}/phase/suggest", response_model=PhaseSuggestion)
async def suggest_phase(trip_id: str, instance_id: str = Depends(get_instance_id)) -> PhaseSuggestion:
    trip = await service.get_trip_or_404(trip_id, instance_id)
    suggested = service.suggested_phase(trip.get("start_date"), trip.get("end_date"), date.today())
    return PhaseSuggestion(current=TripPhase(trip["phase"]), suggested=suggested)


@router.post("/{trip_id}/phase", response_model=Trip)
async def change_phase(
    trip_id: str,
    payload: PhaseChange,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
) -> Trip:
    updated = await service.set_phase(trip, payload.phase, user)
    return Trip(**service.doc_to_model(updated, Trip))


@router.post("/phases/auto-advance")
async def auto_advance(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    if instance_id not in user.roles:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not a member of this instance")
    changed = await service.auto_advance(instance_id, date.today())
    return {"advanced": len(changed), "changes": changed}


@router.get("/{trip_id}/participants", response_model=list[Participant])
async def list_participants(trip_id: str, instance_id: str = Depends(get_instance_id)) -> list[Participant]:
    await service.get_trip_or_404(trip_id, instance_id)
    participants = await couch.db.find_docs(
        settings.couchdb_db, {"type": "participant", "trip_id": trip_id}
    )
    return [Participant(**service.doc_to_model(p, Participant)) for p in participants]


@router.post("/{trip_id}/participants", response_model=Participant, status_code=201)
async def add_participant(
    trip_id: str,
    payload: ParticipantAdd,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
) -> Participant:
    service.ensure_writable(trip)
    participant = await service.add_participant(
        trip["instance_id"], trip_id, payload.user_id, payload.role.value, payload.payment_share
    )
    await service.log_audit(
        trip["instance_id"], user.id, "participant.added", trip_id,
        {"user_id": payload.user_id, "role": payload.role.value},
    )
    return Participant(**service.doc_to_model(participant, Participant))


@router.patch("/{trip_id}/participants/{user_id}", response_model=Participant)
async def update_participant(
    trip_id: str,
    user_id: str,
    payload: ParticipantUpdate,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
) -> Participant:
    service.ensure_writable(trip)
    participants = await couch.db.find_docs(
        settings.couchdb_db, {"type": "participant", "trip_id": trip_id, "user_id": user_id}
    )
    if not participants:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Participant not found")
    participant = participants[0]
    if payload.role is not None:
        participant["role"] = payload.role.value
    if payload.payment_share is not None:
        participant["payment_share"] = payload.payment_share
    await couch.db.put_doc(settings.couchdb_db, participant)
    await service.log_audit(
        trip["instance_id"], user.id, "participant.updated", trip_id,
        {"user_id": user_id, **payload.model_dump(exclude_none=True)},
    )
    return Participant(**service.doc_to_model(participant, Participant))


@router.delete("/{trip_id}/participants/{user_id}", status_code=204)
async def remove_participant(
    trip_id: str,
    user_id: str,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
) -> None:
    service.ensure_writable(trip)
    participants = await couch.db.find_docs(
        settings.couchdb_db, {"type": "participant", "trip_id": trip_id, "user_id": user_id}
    )
    if not participants:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Participant not found")
    await couch.db.delete_doc(settings.couchdb_db, participants[0]["_id"])
    await service.log_audit(trip["instance_id"], user.id, "participant.removed", trip_id, {"user_id": user_id})
