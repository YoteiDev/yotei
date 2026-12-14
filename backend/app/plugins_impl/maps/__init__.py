from fastapi import APIRouter, Depends

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ...core.plugins import Plugin
from ...modules.trips import service as trips_service
from . import service

router = APIRouter(prefix="/v1/maps", tags=["maps"])


@router.get("/search")
async def search(q: str, limit: int = 5, instance_id: str = Depends(get_instance_id)):
    return await service.search(q, limit, instance_id)


@router.get("/reverse")
async def reverse(lat: float, lng: float, instance_id: str = Depends(get_instance_id)):
    return await service.reverse(lat, lng, instance_id)


@router.post("/poi", status_code=201)
async def create_poi_from_search(
    payload: dict,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
):
    from ...modules.places import service as places_service

    for trip_id in payload.get("trip_ids") or []:
        await places_service.require_trip_editor(trip_id, user, instance_id)
    poi = {
        "_id": places_service.new_id("poi"),
        "type": "poi",
        "instance_id": instance_id,
        "name": payload.get("name") or payload.get("label"),
        "category": payload.get("category", "place"),
        "country": payload.get("country", ""),
        "city": payload.get("city", ""),
        "address": payload.get("address") or payload.get("label"),
        "latitude": payload.get("lat"),
        "longitude": payload.get("lng"),
        "link": payload.get("link"),
        "parent_id": payload.get("parent_id"),
        "trip_ids": payload.get("trip_ids") or [],
        "group_labels": payload.get("group_labels") or [],
        "visited": False,
        "photos": [],
        "notes": [],
        "details": payload.get("details") or {},
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, poi)
    await trips_service.log_audit(
        instance_id, user.id, "poi.created", poi["_id"], {"name": poi["name"], "source": "maps_search"}
    )
    from ...modules.places.schemas import Poi

    return Poi(**trips_service.doc_to_model(poi, Poi))


async def maps_search(query: str, instance_id: str = "default") -> list[dict] | None:
    return await service.search(query, 5, instance_id)


plugin = Plugin(
    name="maps",
    version="0.1.0",
    description=(
        "Address search / geocoding (Nominatim default, self-hostable; "
        "Google Places optional). Hook: maps_search(query)"
    ),
    router=router,
    default_settings={
        "provider": "nominatim",
        "base_url": "https://nominatim.openstreetmap.org",
        "api_key": "",
        "cache_ttl_seconds": 86400,
        "user_agent": "Yotei/0.1 (self-hosted vacation planner)",
    },
    hooks={"maps_search": maps_search},
)
