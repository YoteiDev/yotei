import secrets

from fastapi import APIRouter, Depends, HTTPException, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ..trips import service as trips_service
from .schemas import Rating, RatingCreate

router = APIRouter(prefix="/v1/ratings", tags=["ratings"])


async def require_trip_participant(trip_id: str, user: User, instance_id: str) -> dict:
    trip = await trips_service.get_trip_or_404(trip_id, instance_id)
    role = await trips_service.trip_role(user, trip)
    is_admin = user.roles.get(instance_id) == "admin"
    if role is None and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Must be a participant of this trip to rate",
        )
    return trip


@router.post("", response_model=Rating, status_code=201)
async def create_rating(
    payload: RatingCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Rating:
    trip = await require_trip_participant(payload.trip_id, user, instance_id)
    rating = {
        "_id": f"rating:{secrets.token_hex(8)}",
        "type": "rating",
        "instance_id": instance_id,
        "trip_id": trip["_id"],
        "target_type": payload.target_type,
        "target_id": payload.target_id,
        "author_id": user.id,
        "score": payload.score,
        "comment": payload.comment,
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, rating)
    await trips_service.log_audit(
        instance_id,
        user.id,
        "rating.created",
        payload.target_id,
        {"trip_id": trip["_id"], "score": payload.score, "phase": trip.get("phase")},
    )
    return Rating(**trips_service.doc_to_model(rating, Rating))


@router.get("", response_model=list[Rating])
async def list_ratings(
    instance_id: str = Depends(get_instance_id),
    trip_id: str | None = None,
    target_id: str | None = None,
    user: User = Depends(get_current_user),
) -> list[Rating]:
    selector = {"type": "rating", "instance_id": instance_id}
    if trip_id:
        selector["trip_id"] = trip_id
    if target_id:
        selector["target_id"] = target_id
    ratings = await couch.db.find_docs(settings.couchdb_db, selector)
    return [Rating(**trips_service.doc_to_model(r, Rating)) for r in ratings]
