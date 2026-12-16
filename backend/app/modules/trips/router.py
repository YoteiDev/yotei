import uuid
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ...core.storage import get_storage
from ..auth import service as auth_service
from . import service
from .schemas import (
    Participant,
    ParticipantAdd,
    ParticipantUpdate,
    PhaseChange,
    PhaseSuggestion,
    Trip,
    TripCreate,
    TripInviteCreate,
    TripInvitePublic,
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
    if trip.get("phase") != TripPhase.PLANNING.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Only trips in planning phase can be deleted",
        )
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


@router.post("/{trip_id}/image")
async def upload_trip_image(
    trip_id: str,
    file: UploadFile,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
    instance_id: str = Depends(get_instance_id),
) -> dict:
    content_type = file.content_type or "application/octet-stream"
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Image required")
    content = await file.read()
    key = f"{instance_id}/trips/{trip_id}-{file.filename or 'image'}"
    storage = get_storage()
    await storage.put(key, content, content_type)
    url = storage.url(key)
    trip["image_url"] = url
    await couch.db.put_doc(settings.couchdb_db, trip)
    await service.log_audit(instance_id, user.id, "trip.image", trip_id, {})
    return {"image_url": url}


@router.post("/{trip_id}/invites", response_model=TripInvitePublic, status_code=201)
async def create_trip_invite(
    trip_id: str,
    payload: TripInviteCreate,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
    instance_id: str = Depends(get_instance_id),
) -> TripInvitePublic:
    role = await service.trip_role(user, trip)
    if role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the trip owner can create invites")
    from ...core.mail import mail_configured, send_mail

    invite, token = await auth_service.create_invite(
        instance_id,
        payload.email,
        role="member",
        created_by=user.id,
        trip_id=trip_id,
        trip_role=payload.role.value,
        require_approval=False,
    )
    link = f"{settings.public_base_url}/invite/{token}"
    invite["link"] = link
    await couch.db.put_doc(settings.couchdb_db, invite)
    if mail_configured():
        send_mail(payload.email, "Yotei Einladung zur Reise", f"Einladung: {link} (72h gültig)")
    return TripInvitePublic(
        id=invite["_id"],
        email=invite["email"],
        trip_role=invite.get("trip_role") or "viewer",
        status=invite["status"],
        link=link,
        expires_at=invite["expires_at"],
        created_at=invite["created_at"],
    )


@router.get("/{trip_id}/invites", response_model=list[TripInvitePublic])
async def list_trip_invites(
    trip_id: str,
    trip: dict = Depends(require_trip_editor),
) -> list[TripInvitePublic]:
    invites = await couch.db.find_docs(settings.couchdb_db, {"type": "invite", "trip_id": trip_id})
    return [
        TripInvitePublic(
            id=i["_id"],
            email=i["email"],
            trip_role=i.get("trip_role") or "viewer",
            status=i["status"],
            link=i.get("link") or "",
            expires_at=i["expires_at"],
            created_at=i["created_at"],
        )
        for i in invites
    ]


@router.get("/{trip_id}/members")
async def list_members(
    trip_id: str,
    trip: dict = Depends(require_trip_editor),
) -> list[dict]:
    participants = await couch.db.find_docs(
        settings.couchdb_db, {"type": "participant", "trip_id": trip_id}
    )
    members = []
    for p in participants:
        try:
            udoc = await couch.db.get_doc(settings.couchdb_db, f"user:{p['user_id']}")
            email, name = udoc.get("email", ""), udoc.get("name", "")
        except LookupError:
            email, name = "", p["user_id"]
        members.append({
            "user_id": p["user_id"], "role": p.get("role", "viewer"),
            "payment_share": p.get("payment_share", 1.0), "email": email, "name": name,
        })
    return members


@router.delete("/{trip_id}/invites/{invite_id}", status_code=204)
async def revoke_trip_invite(
    trip_id: str,
    invite_id: str,
    trip: dict = Depends(require_trip_editor),
    user: User = Depends(get_current_user),
) -> None:
    role = await service.trip_role(user, trip)
    if role != "owner":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Only the trip owner can revoke invites")
    invites = await couch.db.find_docs(settings.couchdb_db, {"type": "invite", "_id": invite_id, "trip_id": trip_id})
    if not invites:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")
    invite = invites[0]
    invite["status"] = "revoked"
    await couch.db.put_doc(settings.couchdb_db, invite)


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
    await auth_service.create_notification(
        payload.user_id,
        "Reise-Einladung",
        f"Du wurdest zur Reise „{trip.get('title', trip_id)}“ hinzugefügt (Rolle: {payload.role.value}).",
        ntype="trip_invite",
        data={"trip_id": trip_id},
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
