from enum import Enum

from pydantic import BaseModel, Field


class PoiCategory(str, Enum):
    PLACE = "place"
    RESTAURANT = "restaurant"
    ACTIVITY = "activity"
    SIGHT = "sight"
    HOTEL = "hotel"


class PoiCreate(BaseModel):
    name: str
    category: PoiCategory = PoiCategory.PLACE
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    opening_hours: str | None = None
    website: str | None = None
    notes: str | None = None
    trip_id: str | None = None


class PoiUpdate(BaseModel):
    name: str | None = None
    category: PoiCategory | None = None
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    opening_hours: str | None = None
    website: str | None = None
    notes: str | None = None


class Poi(BaseModel):
    id: str
    type: str = "poi"
    instance_id: str
    trip_id: str | None = None
    name: str
    category: PoiCategory = PoiCategory.PLACE
    address: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    opening_hours: str | None = None
    website: str | None = None
    notes: str | None = None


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


class ItineraryItemCreate(BaseModel):
    date: str
    time: str | None = None
    title: str
    ref_type: str | None = None
    ref_id: str | None = None
    notes: str | None = None
    position: int = 0


class ItineraryItemUpdate(BaseModel):
    date: str | None = None
    time: str | None = None
    title: str | None = None
    ref_type: str | None = None
    ref_id: str | None = None
    notes: str | None = None
    position: int | None = None


class ItineraryItem(BaseModel):
    id: str
    type: str = "itinerary_item"
    instance_id: str
    trip_id: str
    date: str
    time: str | None = None
    title: str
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
