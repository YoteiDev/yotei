from datetime import datetime
from enum import Enum

from pydantic import BaseModel, Field, field_validator


class PoiCategory(str, Enum):
    PLACE = "place"
    CITY = "city"
    TOWN = "town"
    VILLAGE = "village"
    HOTEL = "hotel"
    RESTAURANT = "restaurant"
    ACTIVITY = "activity"
    SHOP = "shop"
    SIGHT = "sight"


class PoiNote(BaseModel):
    text: str
    author_id: str
    created_at: str


class PoiCreate(BaseModel):
    name: str
    category: PoiCategory = PoiCategory.PLACE
    country: str
    city: str
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    link: str | None = None
    parent_id: str | None = None
    trip_ids: list[str] = []
    group_labels: list[str] = []
    details: dict = {}


class PoiCreateFromIdea(BaseModel):
    # Beim Anlegen aus einer Idee werden name/link aus der Idee übernommen
    name: str | None = None
    category: PoiCategory = PoiCategory.PLACE
    country: str | None = None
    city: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    link: str | None = None
    parent_id: str | None = None
    trip_ids: list[str] = []
    group_labels: list[str] = []
    details: dict = {}


class PoiUpdate(BaseModel):
    name: str | None = None
    category: PoiCategory | None = None
    country: str | None = None
    city: str | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    link: str | None = None
    visited: bool | None = None
    parent_id: str | None = None
    trip_ids: list[str] | None = None
    group_labels: list[str] | None = None
    details: dict | None = None


class Poi(BaseModel):
    id: str
    type: str = "poi"
    instance_id: str
    name: str
    category: PoiCategory = PoiCategory.PLACE
    country: str
    city: str
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    link: str | None = None
    visited: bool = False
    parent_id: str | None = None
    trip_ids: list[str] = []
    group_labels: list[str] = []
    photos: list[str] = []
    notes: list[PoiNote] = []
    details: dict = {}
    created_at: str


class StayCreate(BaseModel):
    poi_id: str
    check_in: str
    check_out: str
    confirmation: str | None = None
    price: int | None = Field(default=None, gt=0)
    currency: str = "EUR"
    create_expense: bool = False


class Stay(BaseModel):
    id: str
    type: str = "stay"
    instance_id: str
    trip_id: str
    poi_id: str
    check_in: str
    check_out: str
    confirmation: str | None = None
    price: int | None = None
    currency: str
    expense_id: str | None = None


class FlightSegment(BaseModel):
    origin: str
    destination: str
    departure: str
    arrival: str
    flight_number: str | None = None


class FlightCreate(BaseModel):
    segments: list[FlightSegment]
    confirmation: str | None = None
    price: int | None = Field(default=None, gt=0)
    currency: str = "EUR"
    create_expense: bool = False
    documents: list[str] = []
    international: bool = False
    airline: str | None = None
    ticket_type: str | None = None
    lounge_access: bool = False


class Flight(BaseModel):
    id: str
    type: str = "flight"
    instance_id: str
    trip_id: str
    segments: list[FlightSegment]
    confirmation: str | None = None
    price: int | None = None
    currency: str
    expense_id: str | None = None
    documents: list[str] = []
    international: bool = False
    airline: str | None = None
    ticket_type: str | None = None
    lounge_access: bool = False


class ItineraryItemKind(str, Enum):
    ITEM = "item"
    NOTE = "note"
    OPEN = "open"
    OPTIONAL = "optional"


class ItineraryTimes(BaseModel):
    time: str | None = None
    end_time: str | None = None


class ItineraryTimeInput(ItineraryTimes):
    @field_validator("time", "end_time")
    @classmethod
    def validate_time(cls, value: str | None) -> str | None:
        if value is None:
            return value
        try:
            parsed = datetime.strptime(value, "%H:%M")
        except ValueError:
            raise ValueError("time must use HH:MM format") from None
        if parsed.strftime("%H:%M") != value:
            raise ValueError("time must use HH:MM format")
        return value


class ItineraryItemCreate(ItineraryTimeInput):
    date: str
    end_date: str | None = None
    title: str
    kind: ItineraryItemKind = ItineraryItemKind.ITEM
    ref_type: str | None = None
    ref_id: str | None = None
    notes: str | None = None
    position: int = 0


class ItineraryItemUpdate(ItineraryTimeInput):
    date: str | None = None
    end_date: str | None = None
    title: str | None = None
    kind: ItineraryItemKind | None = None
    ref_type: str | None = None
    ref_id: str | None = None
    notes: str | None = None
    position: int | None = None


class ItineraryItem(ItineraryTimes):
    id: str
    type: str = "itinerary_item"
    instance_id: str
    trip_id: str
    date: str
    end_date: str | None = None
    title: str
    kind: ItineraryItemKind = ItineraryItemKind.ITEM
    ref_type: str | None = None
    ref_id: str | None = None
    notes: str | None = None
    position: int = 0


class TransitMode(str, Enum):
    DRIVING = "driving"
    WALKING = "walking"
    TRANSIT = "transit"


class TransitLink(BaseModel):
    url: str
    mode: TransitMode
    origin: str
    destination: str
