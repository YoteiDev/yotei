from datetime import date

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
    ItineraryItemKind,
    ItineraryItemUpdate,
    Poi,
    PoiCreate,
    PoiCreateFromIdea,
    PoiUpdate,
    Stay,
    StayCreate,
    TransitLink,
    TransitMode,
)

router = APIRouter(prefix="/v1", tags=["places"])

PLACE_CATEGORIES = {"place", "city", "town", "village"}


def _value(value: object) -> str:
    return str(getattr(value, "value", value))


def _poi_id(value: str) -> str:
    return value if value.startswith("poi:") else f"poi:{value}"


def _is_place(category: object) -> bool:
    return _value(category) in PLACE_CATEGORIES


async def _validated_parent_id(
    parent_id: str | None,
    category: object,
    instance_id: str,
    poi_id: str | None = None,
) -> str | None:
    if _is_place(category):
        if parent_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Places cannot have a parent POI",
            )
        return None
    if not parent_id:
        return None
    normalized = _poi_id(parent_id)
    if poi_id and normalized == _poi_id(poi_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A POI cannot be its own parent")
    parent = await get_poi(normalized, instance_id)
    if not _is_place(parent.category):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="parent_id must reference a place POI",
        )
    seen = {normalized}
    current = parent
    while current.parent_id:
        current_id = _poi_id(current.parent_id)
        if (poi_id and current_id == _poi_id(poi_id)) or current_id in seen:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="POI parent cycle detected")
        seen.add(current_id)
        current = await get_poi(current_id, instance_id)
    return normalized


def _validate_itinerary(
    item_date: str,
    end_date: str | None,
    time: str | None,
    end_time: str | None,
    kind: object,
    ref_type: str | None,
    ref_id: str | None,
) -> None:
    try:
        start = date.fromisoformat(item_date)
        end = date.fromisoformat(end_date) if end_date else start
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="Dates must use YYYY-MM-DD format"
        ) from None
    if end < start:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_date must not be before date")
    if end == start and time and end_time and end_time <= time:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="end_time must be after time")
    kind_value = _value(kind)
    if bool(ref_type) != bool(ref_id):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="ref_type and ref_id must be set together")
    if kind_value in (ItineraryItemKind.NOTE.value, ItineraryItemKind.OPEN.value) and ref_type:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Placeholders cannot reference a POI")
    if kind_value == ItineraryItemKind.OPTIONAL.value and ref_type != "poi":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Optional entries must reference a POI")


@router.post("/pois", response_model=Poi, status_code=201)
async def create_poi(
    payload: PoiCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Poi:
    payload.parent_id = await _validated_parent_id(payload.parent_id, payload.category, instance_id)
    for trip_id in payload.trip_ids:
        await service.require_trip_editor(trip_id, user, instance_id)
    poi = {
        "_id": service.new_id("poi"),
        "type": "poi",
        "instance_id": instance_id,
        "visited": False,
        "photos": [],
        "notes": [],
        **payload.model_dump(),
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, poi)
    await trips_service.log_audit(instance_id, user.id, "poi.created", poi["_id"], {"name": payload.name})
    return Poi(**trips_service.doc_to_model(poi, Poi))


@router.get("/pois", response_model=list[Poi])
async def list_pois(
    instance_id: str = Depends(get_instance_id),
    trip_id: str | None = None,
    category: str | None = None,
    visited: bool | None = None,
    q: str | None = None,
    group_label: str | None = None,
    user: User = Depends(get_current_user),
) -> list[Poi]:
    pois = await couch.db.find_docs(settings.couchdb_db, {"type": "poi", "instance_id": instance_id})
    if trip_id:
        pois = [p for p in pois if trip_id in (p.get("trip_ids") or [])]
    if category:
        pois = [p for p in pois if p.get("category") == category]
    if visited is not None:
        pois = [p for p in pois if p.get("visited", False) == visited]
    if group_label:
        pois = [p for p in pois if group_label in (p.get("group_labels") or [])]
    if q:
        needle = q.lower()
        pois = [
            p for p in pois
            if needle in (p.get("name") or "").lower()
            or needle in (p.get("city") or "").lower()
            or needle in (p.get("country") or "").lower()
        ]
    return [Poi(**trips_service.doc_to_model(p, Poi)) for p in pois]


@router.post("/pois/from-idea/{idea_id}", response_model=Poi, status_code=201)
async def create_poi_from_idea(
    idea_id: str,
    payload: PoiCreateFromIdea,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Poi:
    ideas = await couch.db.find_docs(settings.couchdb_db, {"type": "idea", "_id": idea_id})
    if not ideas or ideas[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Idea not found")
    idea = ideas[0]
    payload.link = payload.link or idea.get("url")
    payload.name = payload.name or idea.get("title") or idea.get("url") or "Idee"
    payload.country = payload.country or "Unbekannt"
    payload.city = payload.city or ""
    created = await create_poi(PoiCreate(**payload.model_dump()), instance_id, user)
    idea["status"] = "assigned"
    idea["poi_id"] = created.id
    await couch.db.put_doc(settings.couchdb_db, idea)
    return created


@router.post("/pois/{poi_id}/notes", response_model=Poi)
async def add_poi_note(
    poi_id: str,
    payload: dict,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Poi:
    await get_poi(poi_id, instance_id)
    raw = await couch.db.get_doc(settings.couchdb_db, poi_id)
    notes = list(raw.get("notes") or [])
    notes.append({"text": payload.get("text", ""), "author_id": user.id, "created_at": trips_service.utcnow()})
    raw["notes"] = notes
    await couch.db.put_doc(settings.couchdb_db, raw)
    return Poi(**trips_service.doc_to_model(raw, Poi))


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
    for trip_id in doc.trip_ids or []:
        trip = await service.require_trip_editor(trip_id, user, instance_id)
        trips_service.ensure_writable(trip)
    raw = await couch.db.get_doc(settings.couchdb_db, poi_id)
    updates = payload.model_dump(exclude_none=True)
    for field in ("address", "latitude", "longitude", "link", "parent_id"):
        if field in payload.model_fields_set and getattr(payload, field) is None:
            updates[field] = None
    category = updates.get("category", doc.category)
    if "parent_id" in payload.model_fields_set or "category" in payload.model_fields_set:
        updates["parent_id"] = await _validated_parent_id(
            updates.get("parent_id", doc.parent_id), category, instance_id, poi_id
        )
    if _is_place(doc.category) and not _is_place(category):
        pois = await couch.db.find_docs(settings.couchdb_db, {"type": "poi", "instance_id": instance_id})
        if any(p.get("parent_id") and _poi_id(p["parent_id"]) == _poi_id(poi_id) for p in pois):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Assign child POIs to another place before changing this place's category",
            )
    if "details" in updates:
        details = dict(raw.get("details") or {})
        details.update(updates.pop("details"))
        raw["details"] = details
    for field, value in updates.items():
        raw[field] = value
    await couch.db.put_doc(settings.couchdb_db, raw)
    await trips_service.log_audit(instance_id, user.id, "poi.updated", poi_id, updates)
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
        "documents": payload.documents,
        "international": payload.international,
        "airline": payload.airline,
        "ticket_type": payload.ticket_type,
        "lounge_access": payload.lounge_access,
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
    _validate_itinerary(
        payload.date,
        payload.end_date,
        payload.time,
        payload.end_time,
        payload.kind,
        payload.ref_type,
        payload.ref_id,
    )
    if payload.ref_type and payload.ref_id:
        # ref_id darf mit oder ohne Präfix ("poi:...") kommen
        ref_id = payload.ref_id.removeprefix(f"{payload.ref_type}:")
        await service.resolve_ref(f"{payload.ref_type}:{ref_id}", instance_id)
        payload.ref_id = ref_id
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
    updates = payload.model_dump(exclude_none=True)
    for field in ("end_date", "time", "end_time", "ref_type", "ref_id", "notes"):
        if field in payload.model_fields_set and getattr(payload, field) is None:
            updates[field] = None
    merged = {**raw, **updates}
    _validate_itinerary(
        merged["date"],
        merged.get("end_date"),
        merged.get("time"),
        merged.get("end_time"),
        merged.get("kind", ItineraryItemKind.ITEM),
        merged.get("ref_type"),
        merged.get("ref_id"),
    )
    if ("ref_type" in updates or "ref_id" in updates) and merged.get("ref_type") and merged.get("ref_id"):
        ref_type = merged["ref_type"]
        ref_id = merged["ref_id"].removeprefix(f"{ref_type}:")
        await service.resolve_ref(f"{ref_type}:{ref_id}", instance_id)
        updates["ref_id"] = ref_id
    for field, value in updates.items():
        raw[field] = value
    await couch.db.put_doc(settings.couchdb_db, raw)
    return ItineraryItem(**trips_service.doc_to_model(raw, ItineraryItem))


@router.delete("/pois/{poi_id}", status_code=204)
async def delete_poi(
    poi_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> None:
    poi = await couch.db.get_doc(settings.couchdb_db, poi_id)
    if poi.get("type") != "poi" or poi.get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="POI not found")
    children = await couch.db.find_docs(settings.couchdb_db, {"type": "poi", "instance_id": instance_id})
    for child in children:
        if child.get("parent_id") and _poi_id(child["parent_id"]) == _poi_id(poi_id):
            child["parent_id"] = None
            await couch.db.put_doc(settings.couchdb_db, child)
    items = await couch.db.find_docs(settings.couchdb_db, {"type": "itinerary_item", "instance_id": instance_id})
    for item in items:
        if item.get("ref_type") == "poi" and _poi_id(item.get("ref_id") or "") == _poi_id(poi_id):
            await couch.db.delete_doc(settings.couchdb_db, item["_id"])
    await couch.db.delete_doc(settings.couchdb_db, poi_id)
    await trips_service.log_audit(instance_id, user.id, "poi.deleted", poi_id, {"name": poi.get("name")})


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
