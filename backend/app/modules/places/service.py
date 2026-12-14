import secrets
from urllib.parse import quote

from fastapi import HTTPException, status

from ...core import couch
from ...core.auth import User
from ...core.config import settings
from ..expenses import service as expenses_service
from ..expenses.schemas import ExpenseCreate, ExpenseItemCreate, ExpenseStatus, Split, SplitMode
from ..trips import service as trips_service
from .schemas import TransitMode

GOOGLE_MAPS_DIR = "https://www.google.com/maps/dir/?api=1"


async def require_trip_editor(trip_id: str, user: User, instance_id: str) -> dict:
    trip = await trips_service.get_trip_or_404(trip_id, instance_id)
    role = await trips_service.trip_role(user, trip)
    if not trips_service.can_edit_trip(role, user, instance_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Trip editor role required")
    return trip


async def require_trip_participant(trip_id: str, user: User, instance_id: str) -> dict:
    return await expenses_service.require_participant(trip_id, user, instance_id)


async def create_expense_for(trip: dict, title: str, category: str, price: int, currency: str, user: User) -> dict:
    participants = await expenses_service.participant_ids(trip["_id"])
    payload = ExpenseCreate(
        title=title,
        currency=currency,
        payer_id=user.id,
        split_mode=SplitMode.WHOLE,
        consumers=[Split(user_id=u, share=1.0) for u in sorted(participants)],
        status=ExpenseStatus.BOOKED,
        category=category,
    )
    expense = await expenses_service.create_expense(trip, payload, user)
    item_payload = ExpenseItemCreate(
        label=title,
        amount=price,
        consumers=[Split(user_id=u, share=1.0) for u in sorted(participants)],
    )
    await expenses_service.add_item(trip, expense["_id"], item_payload, user)
    return expense


def location_query(doc: dict) -> str:
    if doc.get("latitude") is not None and doc.get("longitude") is not None:
        return f"{doc['latitude']},{doc['longitude']}"
    return doc.get("address") or doc.get("name", "")


def transit_url(origin_doc: dict, destination_doc: dict, mode: TransitMode) -> str:
    origin = quote(location_query(origin_doc))
    destination = quote(location_query(destination_doc))
    return f"{GOOGLE_MAPS_DIR}&origin={origin}&destination={destination}&travelmode={mode.value}"


async def resolve_ref(ref: str, instance_id: str) -> dict:
    prefix, _, doc_id = ref.partition(":")
    if prefix not in ("poi", "stay", "flight") or not doc_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid ref: {ref}")
    try:
        doc = await couch.db.get_doc(settings.couchdb_db, ref)
    except Exception:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{ref} not found")
    if doc.get("type") != prefix or doc.get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{ref} not found")
    return doc


def new_id(prefix: str) -> str:
    return f"{prefix}:{secrets.token_hex(8)}"
