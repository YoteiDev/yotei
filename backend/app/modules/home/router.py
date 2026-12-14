from datetime import date

from fastapi import APIRouter, Depends

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id
from ..expenses import service as expenses_service
from ..trips import service as trips_service
from ..trips.schemas import Trip, TripPhase
from .schemas import HistoryEntry, HomeOverview, HomeStats, HomeTripCard, OpenDebts

router = APIRouter(prefix="/v1/home", tags=["home"])


@router.get("", response_model=HomeOverview)
async def home_overview(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> HomeOverview:
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance_id})

    active = await trips_service.active_trip(instance_id, date.today())
    active_card = None
    next_card = None
    if active:
        role = await trips_service.trip_role(user, active)
        active_card = HomeTripCard(
            trip=Trip(**trips_service.doc_to_model(active, Trip)), role=role
        )
    upcoming = [
        t
        for t in trips
        if t["_id"] != (active["_id"] if active else None)
        and t.get("phase") not in (TripPhase.HISTORY.value,)
        and t.get("phase") != TripPhase.DURING.value
    ]
    upcoming.sort(key=lambda t: t.get("start_date") or "9999")
    if upcoming:
        role = await trips_service.trip_role(user, upcoming[0])
        next_card = HomeTripCard(
            trip=Trip(**trips_service.doc_to_model(upcoming[0], Trip)), role=role
        )

    open_debts = []
    spent_per_currency: dict[str, int] = {}
    for t in trips:
        summary = await expenses_service.compute_summary(instance_id, t["_id"], user.default_currency)
        for currency, amount in summary["totals"].items():
            spent_per_currency[currency] = spent_per_currency.get(currency, 0) + amount
        settlements = [
            s for entries in summary["suggested_settlements"].values() for s in entries
        ]
        if settlements:
            open_debts.append(
                OpenDebts(
                    trip_id=t["_id"],
                    trip_title=t.get("title", ""),
                    settlements=settlements,
                    totals=summary["totals"],
                )
            )

    history = []
    for t in trips:
        if t.get("phase") != TripPhase.HISTORY.value:
            continue
        media = await couch.db.find_docs(settings.couchdb_db, {"type": "media", "trip_id": t["_id"]})
        ratings = await couch.db.find_docs(settings.couchdb_db, {"type": "rating", "trip_id": t["_id"]})
        gallery = [
            {"id": m["_id"], "url": m.get("url"), "kind": m.get("kind"), "filename": m.get("filename")}
            for m in media
            if m.get("kind") == "photo"
        ]
        history.append(
            HistoryEntry(
                trip=Trip(**trips_service.doc_to_model(t, Trip)),
                gallery=gallery,
                media_count=len(media),
                rating_count=len(ratings),
            )
        )

    pois = await couch.db.find_docs(settings.couchdb_db, {"type": "poi", "instance_id": instance_id})
    media_all = await couch.db.find_docs(settings.couchdb_db, {"type": "media", "instance_id": instance_id})
    ratings_all = await couch.db.find_docs(settings.couchdb_db, {"type": "rating", "instance_id": instance_id})
    stats = HomeStats(
        trips_total=len(trips),
        trips_completed=sum(1 for t in trips if t.get("phase") == TripPhase.HISTORY.value),
        trips_active=sum(1 for t in trips if t.get("phase") == TripPhase.DURING.value),
        spent_per_currency=spent_per_currency,
        spent_default_currency=await _spent_default(instance_id, trips, user.default_currency),
        default_currency=user.default_currency,
        pois_total=len(pois),
        pois_visited=sum(1 for p in pois if p.get("visited")),
        media_count=len(media_all),
        ratings_count=len(ratings_all),
    )

    return HomeOverview(
        active_trip=active_card,
        next_trip=next_card,
        open_debts=open_debts,
        history=history,
        stats=stats,
        settings={"admin_panel_url": "/admin/", "instance_id": instance_id},
    )


async def _spent_default(instance_id: str, trips: list[dict], currency: str) -> int:
    total = 0
    for t in trips:
        summary = await expenses_service.compute_summary(instance_id, t["_id"], currency)
        total += summary["totals_default"].get(currency, 0)
    return total
