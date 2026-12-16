from enum import Enum

from pydantic import BaseModel


class TripPhase(str, Enum):
    PLANNING = "planning"
    PRE_TRIP = "pre_trip"
    DURING = "during"
    PRE_RETURN = "pre_return"
    HISTORY = "history"


class ParticipantRole(str, Enum):
    OWNER = "owner"
    EDITOR = "editor"
    VIEWER = "viewer"


class TripCreate(BaseModel):
    title: str
    description: str | None = None
    labels: list[str] = []
    start_date: str | None = None
    end_date: str | None = None


class TripUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    labels: list[str] | None = None
    start_date: str | None = None
    end_date: str | None = None


class Trip(BaseModel):
    id: str
    type: str = "trip"
    instance_id: str
    title: str
    description: str | None = None
    labels: list[str] = []
    start_date: str | None = None
    end_date: str | None = None
    phase: TripPhase = TripPhase.PLANNING
    image_url: str | None = None


class TripInviteCreate(BaseModel):
    email: str
    role: ParticipantRole = ParticipantRole.VIEWER


class TripInvitePublic(BaseModel):
    id: str
    email: str
    trip_role: str
    status: str
    link: str
    expires_at: str
    created_at: str


class PhaseChange(BaseModel):
    phase: TripPhase


class PhaseSuggestion(BaseModel):
    current: TripPhase
    suggested: TripPhase


class ParticipantAdd(BaseModel):
    user_id: str
    role: ParticipantRole = ParticipantRole.VIEWER
    payment_share: float = 1.0


class ParticipantUpdate(BaseModel):
    role: ParticipantRole | None = None
    payment_share: float | None = None


class Participant(BaseModel):
    id: str
    type: str = "participant"
    instance_id: str
    trip_id: str
    user_id: str
    role: ParticipantRole
    payment_share: float = 1.0
