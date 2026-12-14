import secrets
from datetime import date, datetime, timezone

from fastapi import HTTPException, status

from ...core import couch
from ...core.auth import User
from ...core.config import settings
from .schemas import ParticipantRole, TripPhase

PHASE_ORDER = [
    TripPhase.PLANNING,
    TripPhase.PRE_TRIP,
    TripPhase.DURING,
    TripPhase.PRE_RETURN,
    TripPhase.HISTORY,
]

PRE_TRIP_WINDOW_DAYS = 7


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def doc_to_model(doc: dict, model) -> dict:
    fields = {}
    for key, value in doc.items():
        name = "id" if key == "_id" else key
        if name in model.model_fields:
            fields[name] = value
    return fields


def suggested_phase(start_date: str | None, end_date: str | None, today: date) -> TripPhase:
    if not start_date or not end_date:
        return TripPhase.PLANNING
    start = date.fromisoformat(start_date)
    end = date.fromisoformat(end_date)
    if today > end:
        return TripPhase.HISTORY
    if today == end:
        return TripPhase.PRE_RETURN
    if today >= start:
        return TripPhase.DURING
    if (start - today).days <= PRE_TRIP_WINDOW_DAYS:
        return TripPhase.PRE_TRIP
    return TripPhase.PLANNING


async def get_trip_or_404(trip_id: str, instance_id: str) -> dict:
    try:
        trip = await couch.db.get_doc(settings.couchdb_db, trip_id)
    except Exception:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    if trip.get("type") != "trip" or trip.get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Trip not found")
    return trip


async def log_audit(instance_id: str, actor_id: str, action: str, target_id: str, details: dict) -> None:
    await couch.db.put_doc(
        settings.couchdb_db,
        {
            "_id": f"audit:{secrets.token_hex(8)}",
            "type": "audit_log",
            "instance_id": instance_id,
            "actor_id": actor_id,
            "action": action,
            "target_id": target_id,
            "details": details,
            "created_at": utcnow(),
        },
    )


async def trip_role(user: User, trip: dict) -> str | None:
    participants = await couch.db.find_docs(
        settings.couchdb_db, {"type": "participant", "trip_id": trip["_id"], "user_id": user.id}
    )
    if participants:
        return participants[0]["role"]
    return None


def can_edit_trip(role: str | None, user: User, instance_id: str) -> bool:
    if role in (ParticipantRole.OWNER.value, ParticipantRole.EDITOR.value):
        return True
    return user.roles.get(instance_id) == "admin"


def ensure_writable(trip: dict) -> None:
    if trip.get("phase") == TripPhase.HISTORY.value:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Trip is in history phase (read-only, except expenses/receipts and place ratings)",
        )


async def add_participant(instance_id: str, trip_id: str, user_id: str, role: str, payment_share: float) -> dict:
    participant = {
        "_id": f"participant:{trip_id}:{user_id}",
        "type": "participant",
        "instance_id": instance_id,
        "trip_id": trip_id,
        "user_id": user_id,
        "role": role,
        "payment_share": payment_share,
    }
    await couch.db.put_doc(settings.couchdb_db, participant)
    return participant


async def set_phase(trip: dict, new_phase: TripPhase, actor: User) -> dict:
    old_phase = trip.get("phase", TripPhase.PLANNING.value)
    trip["phase"] = new_phase.value
    trip["updated_at"] = utcnow()
    await couch.db.put_doc(settings.couchdb_db, trip)
    await log_audit(
        trip["instance_id"],
        actor.id,
        "trip.phase_changed",
        trip["_id"],
        {"from": old_phase, "to": new_phase.value},
    )
    return trip


async def active_trip(instance_id: str, today: date) -> dict | None:
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance_id})
    if not trips:
        return None
    during = [t for t in trips if t.get("phase") == TripPhase.DURING.value]
    if during:
        return min(during, key=lambda t: t.get("start_date") or "9999")
    upcoming = [
        t
        for t in trips
        if t.get("phase") != TripPhase.HISTORY.value
        and suggested_phase(t.get("start_date"), t.get("end_date"), today)
        in (TripPhase.PRE_TRIP, TripPhase.DURING)
    ]
    if upcoming:
        return min(upcoming, key=lambda t: t.get("start_date") or "9999")
    return None


async def trip_overview(instance_id: str, trip_id: str, today: date) -> dict:
    trip = await get_trip_or_404(trip_id, instance_id)
    participants = await couch.db.find_docs(
        settings.couchdb_db, {"type": "participant", "trip_id": trip_id}
    )
    counts = {}
    for doc_type in ("poi", "stay", "flight", "itinerary_item", "expense", "rating"):
        docs = await couch.db.find_docs(
            settings.couchdb_db, {"type": doc_type, "trip_id": trip_id}
        )
        if doc_type == "poi":
            docs = [
                d for d in await couch.db.find_docs(settings.couchdb_db, {"type": "poi", "instance_id": instance_id})
                if trip_id in (d.get("trip_ids") or [])
            ]
        counts[doc_type] = len(docs)
    return {
        "trip": trip,
        "phase_suggestion": suggested_phase(trip.get("start_date"), trip.get("end_date"), today).value,
        "participants": participants,
        "counts": counts,
    }


async def auto_advance(instance_id: str, today: date) -> list[dict]:
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance_id})
    changed = []
    for trip in trips:
        suggested = suggested_phase(trip.get("start_date"), trip.get("end_date"), today)
        current = TripPhase(trip.get("phase", TripPhase.PLANNING.value))
        if PHASE_ORDER.index(suggested) > PHASE_ORDER.index(current):
            trip["phase"] = suggested.value
            trip["updated_at"] = utcnow()
            await couch.db.put_doc(settings.couchdb_db, trip)
            await log_audit(
                instance_id,
                "system",
                "trip.phase_auto_advanced",
                trip["_id"],
                {"from": current.value, "to": suggested.value, "reason": "date-based"},
            )
            changed.append({"trip_id": trip["_id"], "from": current.value, "to": suggested.value})
    return changed
