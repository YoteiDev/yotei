from enum import Enum

from pydantic import BaseModel


class MediaKind(str, Enum):
    PHOTO = "photo"
    VIDEO = "video"


class Media(BaseModel):
    id: str
    type: str = "media"
    instance_id: str
    trip_id: str
    kind: MediaKind
    filename: str
    storage_key: str
    content_type: str
    size: int
    url: str
    uploaded_by: str
    created_at: str
