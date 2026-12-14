from pydantic import BaseModel

from ..trips.schemas import Trip


class HomeTripCard(BaseModel):
    trip: Trip
    role: str | None = None


class OpenDebts(BaseModel):
    trip_id: str
    trip_title: str
    settlements: list[dict]
    totals: dict[str, int]


class HistoryEntry(BaseModel):
    trip: Trip
    gallery: list[dict]
    media_count: int
    rating_count: int


class HomeStats(BaseModel):
    trips_total: int
    trips_completed: int
    trips_active: int
    spent_per_currency: dict[str, int]
    spent_default_currency: int
    default_currency: str
    pois_total: int
    pois_visited: int
    media_count: int
    ratings_count: int


class HomeOverview(BaseModel):
    active_trip: HomeTripCard | None
    next_trip: HomeTripCard | None
    open_debts: list[OpenDebts]
    history: list[HistoryEntry]
    stats: HomeStats
    settings: dict
