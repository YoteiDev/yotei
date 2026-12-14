from enum import Enum

from pydantic import BaseModel


class TripPhase(str, Enum):
    PLANNING = "planning"
    PRE_TRIP = "pre_trip"
    DURING = "during"
    PRE_RETURN = "pre_return"
    HISTORY = "history"


class TripCreate(BaseModel):
    title: str
    start_date: str | None = None
    end_date: str | None = None


class Trip(BaseModel):
    id: str
    type: str = "trip"
    instance_id: str
    title: str
    start_date: str | None = None
    end_date: str | None = None
    phase: TripPhase = TripPhase.PLANNING
