import secrets

from fastapi import APIRouter, Depends, HTTPException, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ..trips import service as trips_service
from .schemas import (
    DEFAULT_PACKING_CATEGORIES,
    Luggage,
    LuggageCreate,
    PackingItem,
    PackingItemCreate,
    PackingItemUpdate,
    PackingList,
    PackingListCreate,
    PackingPass,
    PackingPassCreate,
)

router = APIRouter(prefix="/v1", tags=["packing"])


async def require_editor(trip_id: str, user: User, instance_id: str) -> dict:
    trip = await trips_service.get_trip_or_404(trip_id, instance_id)
    role = await trips_service.trip_role(user, trip)
    if not trips_service.can_edit_trip(role, user, instance_id):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Trip editor role required")
    return trip


async def get_list_or_404(list_id: str, instance_id: str) -> dict:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "packing_list", "_id": list_id})
    if not docs or docs[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Packing list not found")
    return docs[0]


@router.post("/trips/{trip_id}/packing-lists", response_model=PackingList, status_code=201)
async def create_list(
    trip_id: str,
    payload: PackingListCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> PackingList:
    trip = await require_editor(trip_id, user, instance_id)
    trips_service.ensure_writable(trip)
    doc = {
        "_id": f"packing_list:{secrets.token_hex(8)}",
        "type": "packing_list",
        "instance_id": instance_id,
        "trip_id": trip["_id"],
        "name": payload.name,
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return PackingList(**trips_service.doc_to_model(doc, PackingList))


@router.get("/trips/{trip_id}/packing-lists", response_model=list[PackingList])
async def list_lists(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> list[PackingList]:
    await trips_service.get_trip_or_404(trip_id, instance_id)
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "packing_list", "trip_id": trip_id})
    return [PackingList(**trips_service.doc_to_model(d, PackingList)) for d in docs]


@router.post("/packing-lists/{list_id}/luggage", response_model=Luggage, status_code=201)
async def create_luggage(
    list_id: str,
    payload: LuggageCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Luggage:
    plist = await get_list_or_404(list_id, instance_id)
    trip = await require_editor(plist["trip_id"], user, instance_id)
    trips_service.ensure_writable(trip)
    existing = await couch.db.find_docs(settings.couchdb_db, {"type": "luggage", "packing_list_id": list_id})
    doc = {
        "_id": f"luggage:{secrets.token_hex(8)}",
        "type": "luggage",
        "instance_id": instance_id,
        "packing_list_id": list_id,
        "name": payload.name,
        "position": len(existing),
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return Luggage(**trips_service.doc_to_model(doc, Luggage))


@router.get("/packing-lists/{list_id}/luggage", response_model=list[Luggage])
async def list_luggage(
    list_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> list[Luggage]:
    await get_list_or_404(list_id, instance_id)
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "luggage", "packing_list_id": list_id})
    docs.sort(key=lambda d: d.get("position", 0))
    return [Luggage(**trips_service.doc_to_model(d, Luggage)) for d in docs]


@router.post("/packing-lists/{list_id}/items", response_model=PackingItem, status_code=201)
async def create_item(
    list_id: str,
    payload: PackingItemCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> PackingItem:
    plist = await get_list_or_404(list_id, instance_id)
    trip = await require_editor(plist["trip_id"], user, instance_id)
    trips_service.ensure_writable(trip)
    if payload.category not in DEFAULT_PACKING_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid category. Allowed: {', '.join(DEFAULT_PACKING_CATEGORIES)}",
        )
    if payload.luggage_id:
        luggage = await couch.db.find_docs(
            settings.couchdb_db, {"type": "luggage", "_id": payload.luggage_id, "packing_list_id": list_id}
        )
        if not luggage:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Luggage not found in this list")
    doc = {
        "_id": f"packing_item:{secrets.token_hex(8)}",
        "type": "packing_item",
        "instance_id": instance_id,
        "packing_list_id": list_id,
        "luggage_id": payload.luggage_id,
        "label": payload.label,
        "category": payload.category,
        "quantity": payload.quantity,
        "checked": False,
        "checks": {},
        "notes": payload.notes,
        "tasks": payload.tasks,
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return PackingItem(**trips_service.doc_to_model(doc, PackingItem))


@router.post("/packing-lists/{list_id}/passes", response_model=PackingPass, status_code=201)
async def create_pass(
    list_id: str,
    payload: PackingPassCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> PackingPass:
    plist = await get_list_or_404(list_id, instance_id)
    trip = await require_editor(plist["trip_id"], user, instance_id)
    trips_service.ensure_writable(trip)
    existing = await couch.db.find_docs(settings.couchdb_db, {"type": "packing_pass", "packing_list_id": list_id})
    doc = {
        "_id": f"packing_pass:{secrets.token_hex(8)}",
        "type": "packing_pass",
        "instance_id": instance_id,
        "packing_list_id": list_id,
        "name": payload.name,
        "position": len(existing),
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return PackingPass(**trips_service.doc_to_model(doc, PackingPass))


@router.get("/packing-lists/{list_id}/passes", response_model=list[PackingPass])
async def list_passes(
    list_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> list[PackingPass]:
    await get_list_or_404(list_id, instance_id)
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "packing_pass", "packing_list_id": list_id})
    docs.sort(key=lambda d: d.get("position", 0))
    return [PackingPass(**trips_service.doc_to_model(d, PackingPass)) for d in docs]


@router.get("/packing-lists/{list_id}/items", response_model=list[PackingItem])
async def list_items(
    list_id: str,
    instance_id: str = Depends(get_instance_id),
    luggage_id: str | None = None,
    category: str | None = None,
    checked: bool | None = None,
    pass_id: str | None = None,
    user: User = Depends(get_current_user),
) -> list[PackingItem]:
    await get_list_or_404(list_id, instance_id)
    if pass_id:
        passes = await couch.db.find_docs(
            settings.couchdb_db, {"type": "packing_pass", "_id": pass_id, "packing_list_id": list_id}
        )
        if not passes:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pass not found in this list")
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "packing_item", "packing_list_id": list_id})
    if luggage_id:
        docs = [d for d in docs if d.get("luggage_id") == luggage_id]
    if category:
        docs = [d for d in docs if d.get("category") == category]
    items = []
    for d in docs:
        effective = d.get("checks", {}).get(pass_id, False) if pass_id else d.get("checked", False)
        d = {**d, "checked": effective}
        if checked is not None and effective != checked:
            continue
        items.append(PackingItem(**trips_service.doc_to_model(d, PackingItem)))
    return items


@router.patch("/packing-items/{item_id}", response_model=PackingItem)
async def update_item(
    item_id: str,
    payload: PackingItemUpdate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> PackingItem:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "packing_item", "_id": item_id})
    if not docs or docs[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")
    plist = await get_list_or_404(docs[0]["packing_list_id"], instance_id)
    trip = await require_editor(plist["trip_id"], user, instance_id)
    trips_service.ensure_writable(trip)
    if payload.category is not None and payload.category not in DEFAULT_PACKING_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid category. Allowed: {', '.join(DEFAULT_PACKING_CATEGORIES)}",
        )
    raw = docs[0]
    updates = payload.model_dump(exclude_none=True)
    pass_id = updates.pop("pass_id", None)
    checked = updates.pop("checked", None)
    if pass_id is not None:
        passes = await couch.db.find_docs(
            settings.couchdb_db, {"type": "packing_pass", "_id": pass_id, "packing_list_id": plist["_id"]}
        )
        if not passes:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Pass not found in this list")
        if checked is not None:
            checks = dict(raw.get("checks", {}))
            checks[pass_id] = checked
            raw["checks"] = checks
    elif checked is not None:
        raw["checked"] = checked
    for field, value in updates.items():
        raw[field] = value
    await couch.db.put_doc(settings.couchdb_db, raw)
    await trips_service.log_audit(
        instance_id, user.id, "packing_item.updated", item_id, {**updates, "pass_id": pass_id, "checked": checked}
    )
    return PackingItem(**trips_service.doc_to_model(raw, PackingItem))


@router.delete("/packing-items/{item_id}", status_code=204)
async def delete_item(
    item_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> None:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "packing_item", "_id": item_id})
    if not docs or docs[0].get("instance_id") != instance_id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Item not found")
    plist = await get_list_or_404(docs[0]["packing_list_id"], instance_id)
    trip = await require_editor(plist["trip_id"], user, instance_id)
    trips_service.ensure_writable(trip)
    await couch.db.delete_doc(settings.couchdb_db, item_id)


@router.get("/packing/categories")
async def list_categories(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    items = await couch.db.find_docs(settings.couchdb_db, {"type": "packing_item", "instance_id": instance_id})
    used = sorted({i["category"] for i in items if i.get("category")})
    return {"default": DEFAULT_PACKING_CATEGORIES, "used": used}
