import uuid

from fastapi import APIRouter, Depends

from ...core import couch
from ...core.config import settings
from ...core.deps import get_instance_id
from .schemas import Trip, TripCreate, TripPhase

router = APIRouter(prefix="/v1/trips", tags=["trips"])


@router.post("", response_model=Trip, status_code=201)
async def create_trip(payload: TripCreate, instance_id: str = Depends(get_instance_id)) -> Trip:
    trip = Trip(
        id=f"trip:{uuid.uuid4()}",
        instance_id=instance_id,
        title=payload.title,
        start_date=payload.start_date,
        end_date=payload.end_date,
        phase=TripPhase.PLANNING,
    )
    await couch.db.put_doc(settings.couchdb_db, {"_id": trip.id, **trip.model_dump()})
    return trip


@router.get("/{trip_id}", response_model=Trip)
async def get_trip(trip_id: str, instance_id: str = Depends(get_instance_id)) -> Trip:
    doc = await couch.db.get_doc(settings.couchdb_db, trip_id)
    return Trip(**{k: v for k, v in doc.items() if k in Trip.model_fields})
