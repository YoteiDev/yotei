import secrets

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ..trips import service as trips_service
from . import service
from .schemas import (
    DEFAULT_CATEGORIES,
    Expense,
    ExpenseCreate,
    ExpenseItem,
    ExpenseItemCreate,
    Settlement,
    SettlementCreate,
    Summary,
)

router = APIRouter(prefix="/v1", tags=["expenses"])


@router.post("/trips/{trip_id}/expenses", response_model=Expense, status_code=201)
async def create_expense(
    trip_id: str,
    payload: ExpenseCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Expense:
    trip = await service.require_participant(trip_id, user, instance_id)
    expense = await service.create_expense(trip, payload, user)
    return Expense(**trips_service.doc_to_model(expense, Expense))


@router.get("/trips/{trip_id}/expenses", response_model=list[Expense])
async def list_expenses(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
    category: str | None = None,
    label: str | None = None,
) -> list[Expense]:
    trip = await service.require_participant(trip_id, user, instance_id)
    expenses = await couch.db.find_docs(
        settings.couchdb_db, {"type": "expense", "trip_id": trip["_id"]}
    )
    if category:
        expenses = [e for e in expenses if (e.get("category") or "uncategorized") == category]
    if label:
        expenses = [e for e in expenses if label in (e.get("labels") or [])]
    return [Expense(**trips_service.doc_to_model(e, Expense)) for e in expenses]


@router.get("/expenses/categories")
async def list_categories(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    expenses = await couch.db.find_docs(
        settings.couchdb_db, {"type": "expense", "instance_id": instance_id}
    )
    used = sorted({e["category"] for e in expenses if e.get("category")})
    return {"default": DEFAULT_CATEGORIES, "used": used}


@router.post("/expenses/{expense_id}/items", response_model=ExpenseItem, status_code=201)
async def add_expense_item(
    expense_id: str,
    payload: ExpenseItemCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> ExpenseItem:
    expenses = await couch.db.find_docs(settings.couchdb_db, {"type": "expense", "_id": expense_id})
    if not expenses:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    trip = await service.require_participant(expenses[0]["trip_id"], user, instance_id)
    item = await service.add_item(trip, expense_id, payload, user)
    return ExpenseItem(**trips_service.doc_to_model(item, ExpenseItem))


@router.get("/trips/{trip_id}/expenses/items", response_model=list[ExpenseItem])
async def list_expense_items(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> list[ExpenseItem]:
    trip = await service.require_participant(trip_id, user, instance_id)
    expenses = await couch.db.find_docs(settings.couchdb_db, {"type": "expense", "trip_id": trip["_id"]})
    expense_ids = {e["_id"] for e in expenses}
    items = await couch.db.find_docs(settings.couchdb_db, {"type": "expense_item", "instance_id": instance_id})
    return [
        ExpenseItem(**trips_service.doc_to_model(i, ExpenseItem))
        for i in items
        if i["expense_id"] in expense_ids
    ]


@router.post("/expenses/{expense_id}/receipt", status_code=201)
async def upload_receipt(
    expense_id: str,
    file: UploadFile,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    expenses = await couch.db.find_docs(settings.couchdb_db, {"type": "expense", "_id": expense_id})
    if not expenses:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    await service.require_participant(expenses[0]["trip_id"], user, instance_id)
    content = await file.read()
    result = await couch.db.put_attachment(
        settings.couchdb_db,
        expense_id,
        file.filename or "receipt",
        content,
        file.content_type or "application/octet-stream",
    )
    await trips_service.log_audit(
        instance_id, user.id, "expense.receipt_uploaded", expense_id, {"filename": file.filename}
    )
    return result


@router.post("/expenses/{expense_id}/book", response_model=Expense)
async def book_expense(
    expense_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Expense:
    expense = await service.book_expense(expense_id, user, instance_id)
    return Expense(**trips_service.doc_to_model(expense, Expense))


@router.post("/expenses/{expense_id}/void")
async def void_expense(
    expense_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    return await service.void_expense(expense_id, user, instance_id)


@router.post("/trips/{trip_id}/settlements", response_model=Settlement, status_code=201)
async def create_settlement(
    trip_id: str,
    payload: SettlementCreate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Settlement:
    trip = await service.require_participant(trip_id, user, instance_id)
    participants = await service.participant_ids(trip_id)
    if payload.from_user not in participants or payload.to_user not in participants:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Both users must be trip participants")
    settlement = {
        "_id": f"settlement:{secrets.token_hex(8)}",
        "type": "settlement",
        "instance_id": instance_id,
        "trip_id": trip["_id"],
        "from_user": payload.from_user,
        "to_user": payload.to_user,
        "amount": payload.amount,
        "currency": payload.currency.upper(),
        "note": payload.note,
        "created_by": user.id,
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, settlement)
    await trips_service.log_audit(
        trip["instance_id"], user.id, "settlement.created", settlement["_id"], {"amount": payload.amount}
    )
    return Settlement(**trips_service.doc_to_model(settlement, Settlement))


@router.get("/trips/{trip_id}/settlements", response_model=list[Settlement])
async def list_settlements(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> list[Settlement]:
    trip = await service.require_participant(trip_id, user, instance_id)
    settlements = await couch.db.find_docs(
        settings.couchdb_db, {"type": "settlement", "trip_id": trip["_id"]}
    )
    return [Settlement(**trips_service.doc_to_model(s, Settlement)) for s in settlements]


@router.get("/trips/{trip_id}/expenses/summary", response_model=Summary)
async def expense_summary(
    trip_id: str,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> Summary:
    trip = await service.require_participant(trip_id, user, instance_id)
    return Summary(**await service.compute_summary(instance_id, trip["_id"], user.default_currency))
