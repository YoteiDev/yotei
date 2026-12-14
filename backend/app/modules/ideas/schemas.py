from enum import Enum

from pydantic import BaseModel, HttpUrl


class IdeaPlatform(str, Enum):
    YOUTUBE = "youtube"
    INSTAGRAM = "instagram"
    TIKTOK = "tiktok"
    GENERIC = "generic"


class IdeaIngest(BaseModel):
    url: HttpUrl
    trip_id: str | None = None


class Idea(BaseModel):
    id: str
    type: str = "idea"
    instance_id: str
    url: str
    platform: IdeaPlatform
    title: str | None = None
    author: str | None = None
    description: str | None = None
    thumbnail_url: str | None = None
    trip_id: str | None = None
    status: str = "inbox"
