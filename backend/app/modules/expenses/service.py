import secrets
from collections import defaultdict

from fastapi import HTTPException, status

from ...core import couch
from ...core.auth import User
from ...core.config import settings
from ..trips import service as trips_service


async def require_participant(trip_id: str, user: User, instance_id: str) -> dict:
    trip = await trips_service.get_trip_or_404(trip_id, instance_id)
    role = await trips_service.trip_role(user, trip)
    is_admin = user.roles.get(instance_id) == "admin"
    if role is None and not is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Must be a participant of this trip",
        )
    return trip


async def participant_ids(trip_id: str) -> set[str]:
    participants = await couch.db.find_docs(settings.couchdb_db, {"type": "participant", "trip_id": trip_id})
    return {p["user_id"] for p in participants}


def split_amount(amount: int, consumers: list[dict]) -> dict[str, int]:
    total_share = sum(c["share"] for c in consumers)
    raw = {c["user_id"]: amount * c["share"] / total_share for c in consumers}
    result = {u: int(v) for u, v in raw.items()}
    remainder = amount - sum(result.values())
    for user_id in sorted(raw, key=lambda u: raw[u] - result[u], reverse=True):
        if remainder <= 0:
            break
        result[user_id] += 1
        remainder -= 1
    return result


async def compute_summary(instance_id: str, trip_id: str) -> dict:
    expenses = await couch.db.find_docs(settings.couchdb_db, {"type": "expense", "trip_id": trip_id})
    expense_ids = {e["_id"] for e in expenses}
    all_items = await couch.db.find_docs(
        settings.couchdb_db, {"type": "expense_item", "instance_id": instance_id}
    )
    items = [i for i in all_items if i["expense_id"] in expense_ids]
    settlements = await couch.db.find_docs(settings.couchdb_db, {"type": "settlement", "trip_id": trip_id})

    totals: dict[str, int] = defaultdict(int)
    paid: dict[tuple[str, str], int] = defaultdict(int)
    owed: dict[tuple[str, str], int] = defaultdict(int)
    expense_by_id = {e["_id"]: e for e in expenses}
    items_by_expense: dict[str, list] = defaultdict(list)
    for item in items:
        items_by_expense[item["expense_id"]].append(item)
    for e in expenses:
        expense_total = sum(i["amount"] for i in items_by_expense[e["_id"]])
        totals[e["currency"]] += expense_total
        paid[(e["payer_id"], e["currency"])] += expense_total
    for item in items:
        expense = expense_by_id[item["expense_id"]]
        for user_id, share_amount in split_amount(item["amount"], item["consumers"]).items():
            owed[(user_id, expense["currency"])] += share_amount
    for s in settlements:
        paid[(s["from_user"], s["currency"])] += s["amount"]
        owed[(s["to_user"], s["currency"])] += s["amount"]

    currencies = set(totals) | {c for _u, c in paid} | {c for _u, c in owed}
    balances: dict[str, list] = {}
    suggested: dict[str, list[dict]] = {}
    for currency in sorted(currencies):
        users = {u for u, c in paid if c == currency} | {u for u, c in owed if c == currency}
        bal = [
            {
                "user_id": u,
                "paid": paid.get((u, currency), 0),
                "owed": owed.get((u, currency), 0),
                "balance": paid.get((u, currency), 0) - owed.get((u, currency), 0),
            }
            for u in sorted(users)
        ]
        balances[currency] = bal
        suggested[currency] = suggest_settlements([dict(b) for b in bal])
    return {"trip_id": trip_id, "totals": dict(totals), "balances": balances, "suggested_settlements": suggested}


def suggest_settlements(balances: list[dict]) -> list[dict]:
    creditors = sorted((b for b in balances if b["balance"] > 0), key=lambda b: -b["balance"])
    debtors = sorted((b for b in balances if b["balance"] < 0), key=lambda b: b["balance"])
    result = []
    i = j = 0
    while i < len(debtors) and j < len(creditors):
        amount = min(-debtors[i]["balance"], creditors[j]["balance"])
        if amount > 0:
            result.append({"from_user": debtors[i]["user_id"], "to_user": creditors[j]["user_id"], "amount": amount})
        debtors[i]["balance"] += amount
        creditors[j]["balance"] -= amount
        if debtors[i]["balance"] == 0:
            i += 1
        if creditors[j]["balance"] == 0:
            j += 1
    return result


async def create_expense(trip: dict, payload, user: User) -> dict:
    participants = await participant_ids(trip["_id"])
    if payload.payer_id not in participants:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Payer must be a trip participant")
    expense = {
        "_id": f"expense:{secrets.token_hex(8)}",
        "type": "expense",
        "instance_id": trip["instance_id"],
        "trip_id": trip["_id"],
        "title": payload.title,
        "location": payload.location,
        "occurred_at": payload.occurred_at,
        "currency": payload.currency.upper(),
        "payer_id": payload.payer_id,
        "created_by": user.id,
        "created_at": trips_service.utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, expense)
    await trips_service.log_audit(
        trip["instance_id"], user.id, "expense.created", expense["_id"], {"title": payload.title}
    )
    return expense


async def add_item(trip: dict, expense_id: str, payload, user: User) -> dict:
    expenses = await couch.db.find_docs(settings.couchdb_db, {"type": "expense", "_id": expense_id})
    if not expenses or expenses[0]["trip_id"] != trip["_id"]:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Expense not found")
    participants = await participant_ids(trip["_id"])
    for consumer in payload.consumers:
        if consumer.user_id not in participants:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Consumer {consumer.user_id} is not a trip participant",
            )
    item = {
        "_id": f"expense_item:{secrets.token_hex(8)}",
        "type": "expense_item",
        "instance_id": trip["instance_id"],
        "expense_id": expense_id,
        "label": payload.label,
        "amount": payload.amount,
        "consumers": [c.model_dump() for c in payload.consumers],
    }
    await couch.db.put_doc(settings.couchdb_db, item)
    return item
