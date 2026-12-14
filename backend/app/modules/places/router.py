from fastapi import APIRouter, Depends, HTTPException, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ..appointments import service as appointments_service
from ..trips import service as trips_service
from . import service
from .schemas import (
    Flight,
    FlightCreate,
    ItineraryItem,
    ItineraryItemCreate,
    ItineraryItemUpdate,
    Poi,
    PoiCreate,
    PoiUpdate,
    Stay,
    StayCreate,
    TransitLink,
    TransitMode,
)

router = APIRouter(prefix="/v1", tags=["places"])


@router.post("/pois", response_model=Poi, status_code=201)
async def create_poi(
    payload: PoiCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Poi:
    if payload.trip_id:
        await service.require_trip_editor(payload.trip_id, user, instance_id)
    poi = {
        "_id": service.new_id("poi"),
        "type": "poi",
        "instance_id": instance_id,
        "trip_id": payload.trip_id,
        **payload.model_dump(exclude={"trip_id"}),
    }
    await couch.db.put_doc(settings.couchdb_db, poi)
    await trips_service.log_audit(instance_id, user.id, "poi.created", poi["_id"], {"name": payload.name})
    return Poi(**trips_service.doc_to_model(poi, Poi))


@router.get("/pois", response_model=list[Poi])
async def list_pois(
    instance_id: str = Depends(get_instance_id),
    trip_id: str | None = None,
    category: str | None = None,
    user: User = Depends(get_current_user),
) -> list[Poi]:
    selector = {"type": "poi", "instance_id": instance_id}
    pois = await couch.db.find_docs(settings.couchdb_db, selector)
    if trip_id:
        pois = [p for p in pois if p.get("trip_id") == trip_id or p.get("trip_id") is None]
    if category:
        pois = [p for p in pois if p.get("category") == category]
    return [Poi(**trips_service.doc_to_model(p, Poi)) for p in pois]


@router.get("/pois/{poi_id}", response_model=Poi)
async def get_poi(poi_id: str, instance_id: str = Depends(get_instance_id)) -> Poi:
    try:
        doc = await couch.db.get_doc(settings.couchdb_db, poi_id)
    except Exception:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="POI not found")
    if doc.get("type") != "poi" or doc.get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="POI not found")
    return Poi(**trips_service.doc_to_model(doc, Poi))


@router.patch("/pois/{poi_id}", response_model=Poi)
async def update_poi(
    poi_id: str,
    payload: PoiUpdate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Poi:
    doc = await get_poi(poi_id, instance_id)
    if doc.trip_id:
        trip = await service.require_trip_editor(doc.trip_id, user, instance_id)
        trips_service.ensure_writable(trip)
    raw = await couch.db.get_doc(settings.couchdb_db, poi_id)
    for field, value in payload.model_dump(exclude_none=True).items():
        raw[field] = value
    await couch.db.put_doc(settings.couchdb_db, raw)
    await trips_service.log_audit(instance_id, user.id, "poi.updated", poi_id, payload.model_dump(exclude_none=True))
    return Poi(**trips_service.doc_to_model(raw, Poi))


@router.post("/trips/{trip_id}/stays", response_model=Stay, status_code=201)
async def create_stay(
    trip_id: str,
    payload: StayCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Stay:
    trip = await service.require_trip_editor(trip_id, user, instance_id)
    trips_service.ensure_writable(trip)
    poi = await get_poi(payload.poi_id, instance_id)
    expense_id = None
    if payload.create_expense and payload.price:
        expense = await service.create_expense_for(
            trip, f"Hotel: {poi.name}", "hotel", payload.price, payload.currency, user
        )
        expense_id = expense["_id"]
    stay = {
        "_id": service.new_id("stay"),
        "type": "stay",
        "instance_id": instance_id,
        "trip_id": trip_id,
        "poi_id": payload.poi_id,
        "check_in": payload.check_in,
        "check_out": payload.check_out,
        "confirmation": payload.confirmation,
        "price": payload.price,
        "currency": payload.currency.upper(),
        "expense_id": expense_id,
    }
    await couch.db.put_doc(settings.couchdb_db, stay)
    await appointments_service.create_appointment_doc(
        instance_id, trip_id, f"Check-in: {poi.name}", payload.check_in, "checkin", user.id,
        location=poi.address, ref_type="stay", ref_id=stay["_id"].split(":", 1)[1],
    )
    await appointments_service.create_appointment_doc(
        instance_id, trip_id, f"Check-out: {poi.name}", payload.check_out, "checkout", user.id,
        location=poi.address, ref_type="stay", ref_id=stay["_id"].split(":", 1)[1],
    )
    await trips_service.log_audit(instance_id, user.id, "stay.created", stay["_id"], {"poi_id": payload.poi_id})
    return Stay(**trips_service.doc_to_model(stay, Stay))


@router.get("/trips/{trip_id}/stays", response_model=list[Stay])
async def list_stays(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> list[Stay]:
    await service.require_trip_participant(trip_id, user, instance_id)
    stays = await couch.db.find_docs(settings.couchdb_db, {"type": "stay", "trip_id": trip_id})
    return [Stay(**trips_service.doc_to_model(s, Stay)) for s in stays]


@router.post("/trips/{trip_id}/flights", response_model=Flight, status_code=201)
async def create_flight(
    trip_id: str,
    payload: FlightCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Flight:
    trip = await service.require_trip_editor(trip_id, user, instance_id)
    trips_service.ensure_writable(trip)
    expense_id = None
    if payload.create_expense and payload.price:
        label = f"{payload.segments[0].origin} → {payload.segments[-1].destination}"
        expense = await service.create_expense_for(
            trip, f"Flug: {label}", "transit", payload.price, payload.currency, user
        )
        expense_id = expense["_id"]
    flight = {
        "_id": service.new_id("flight"),
        "type": "flight",
        "instance_id": instance_id,
        "trip_id": trip_id,
        "segments": [s.model_dump() for s in payload.segments],
        "confirmation": payload.confirmation,
        "price": payload.price,
        "currency": payload.currency.upper(),
        "expense_id": expense_id,
    }
    await couch.db.put_doc(settings.couchdb_db, flight)
    first = payload.segments[0]
    await appointments_service.create_appointment_doc(
        instance_id, trip_id,
        f"Abflug: {first.origin} → {first.destination}",
        first.departure, "ticket", user.id,
        end=payload.segments[-1].arrival, location=first.origin,
        ref_type="flight", ref_id=flight["_id"].split(":", 1)[1],
        notes=payload.confirmation,
    )
    await trips_service.log_audit(instance_id, user.id, "flight.created", flight["_id"], {})
    return Flight(**trips_service.doc_to_model(flight, Flight))


@router.get("/trips/{trip_id}/flights", response_model=list[Flight])
async def list_flights(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> list[Flight]:
    await service.require_trip_participant(trip_id, user, instance_id)
    flights = await couch.db.find_docs(settings.couchdb_db, {"type": "flight", "trip_id": trip_id})
    return [Flight(**trips_service.doc_to_model(f, Flight)) for f in flights]


@router.post("/trips/{trip_id}/itinerary", response_model=ItineraryItem, status_code=201)
async def create_itinerary_item(
    trip_id: str,
    payload: ItineraryItemCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> ItineraryItem:
    trip = await service.require_trip_editor(trip_id, user, instance_id)
    trips_service.ensure_writable(trip)
    if payload.ref_type and payload.ref_id:
        await service.resolve_ref(f"{payload.ref_type}:{payload.ref_id}", instance_id)
    item = {
        "_id": service.new_id("itinerary_item"),
        "type": "itinerary_item",
        "instance_id": instance_id,
        "trip_id": trip_id,
        **payload.model_dump(),
    }
    await couch.db.put_doc(settings.couchdb_db, item)
    return ItineraryItem(**trips_service.doc_to_model(item, ItineraryItem))


@router.get("/trips/{trip_id}/itinerary", response_model=list[ItineraryItem])
async def list_itinerary(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
    date: str | None = None,
) -> list[ItineraryItem]:
    await service.require_trip_participant(trip_id, user, instance_id)
    items = await couch.db.find_docs(settings.couchdb_db, {"type": "itinerary_item", "trip_id": trip_id})
    if date:
        items = [i for i in items if i.get("date") == date]
    items.sort(key=lambda i: (i.get("date", ""), i.get("time") is None, i.get("time") or "", i.get("position", 0)))
    return [ItineraryItem(**trips_service.doc_to_model(i, ItineraryItem)) for i in items]


@router.patch("/itinerary/{item_id}", response_model=ItineraryItem)
async def update_itinerary_item(
    item_id: str,
    payload: ItineraryItemUpdate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> ItineraryItem:
    items = await couch.db.find_docs(settings.couchdb_db, {"type": "itinerary_item", "_id": item_id})
    if not items or items[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Itinerary item not found")
    trip = await service.require_trip_editor(items[0]["trip_id"], user, instance_id)
    trips_service.ensure_writable(trip)
    raw = items[0]
    for field, value in payload.model_dump(exclude_none=True).items():
        raw[field] = value
    await couch.db.put_doc(settings.couchdb_db, raw)
    return ItineraryItem(**trips_service.doc_to_model(raw, ItineraryItem))


@router.delete("/itinerary/{item_id}", status_code=204)
async def delete_itinerary_item(
    item_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> None:
    items = await couch.db.find_docs(settings.couchdb_db, {"type": "itinerary_item", "_id": item_id})
    if not items or items[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Itinerary item not found")
    trip = await service.require_trip_editor(items[0]["trip_id"], user, instance_id)
    trips_service.ensure_writable(trip)
    await couch.db.delete_doc(settings.couchdb_db, item_id)


@router.get("/trips/{trip_id}/transit", response_model=TransitLink)
async def transit_link(
    trip_id: str,
    from_ref: str,
    to_ref: str,
    mode: TransitMode = TransitMode.DRIVING,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> TransitLink:
    await service.require_trip_participant(trip_id, user, instance_id)
    origin = await service.resolve_ref(from_ref, instance_id)
    destination = await service.resolve_ref(to_ref, instance_id)
    return TransitLink(
        url=service.transit_url(origin, destination, mode),
        mode=mode,
        origin=service.location_query(origin),
        destination=service.location_query(destination),
    )
