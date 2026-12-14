from enum import Enum

from pydantic import BaseModel


class AppointmentKind(str, Enum):
    GENERAL = "general"
    CHECKIN = "checkin"
    CHECKOUT = "checkout"
    TICKET = "ticket"
    TRANSIT = "transit"


class AppointmentCreate(BaseModel):
    title: str
    start: str
    end: str | None = None
    location: str | None = None
    kind: AppointmentKind = AppointmentKind.GENERAL
    ref_type: str | None = None
    ref_id: str | None = None
    notes: str | None = None


class AppointmentUpdate(BaseModel):
    title: str | None = None
    start: str | None = None
    end: str | None = None
    location: str | None = None
    kind: AppointmentKind | None = None
    ref_type: str | None = None
    ref_id: str | None = None
    notes: str | None = None
    done: bool | None = None


class Appointment(BaseModel):
    id: str
    type: str = "appointment"
    instance_id: str
    trip_id: str | None = None
    title: str
    start: str
    end: str | None = None
    location: str | None = None
    kind: AppointmentKind = AppointmentKind.GENERAL
    ref_type: str | None = None
    ref_id: str | None = None
    notes: str | None = None
    done: bool = False
    created_by: str
    created_at: str
