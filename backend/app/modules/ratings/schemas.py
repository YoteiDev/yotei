from pydantic import BaseModel, Field


class RatingCreate(BaseModel):
    trip_id: str
    target_type: str = "poi"
    target_id: str
    score: int = Field(ge=1, le=5)
    comment: str | None = None


class Rating(BaseModel):
    id: str
    type: str = "rating"
    instance_id: str
    trip_id: str
    target_type: str
    target_id: str
    author_id: str
    score: int
    comment: str | None = None
    created_at: str
