import uuid

from fastapi import APIRouter, Depends

from ...core import couch
from ...core.config import settings
from ...core.deps import get_instance_id
from .schemas import Idea, IdeaIngest
from .service import detect_platform, fetch_metadata

router = APIRouter(prefix="/v1/ideas", tags=["ideas"])


@router.post("/ingest", response_model=Idea, status_code=201)
async def ingest_idea(payload: IdeaIngest, instance_id: str = Depends(get_instance_id)) -> Idea:
    url = str(payload.url)
    platform = detect_platform(url)
    meta = await fetch_metadata(url, platform)
    idea = Idea(
        id=f"idea:{uuid.uuid4()}",
        instance_id=instance_id,
        url=url,
        platform=platform,
        trip_id=payload.trip_id,
        **meta,
    )
    await couch.db.put_doc(settings.couchdb_db, {"_id": idea.id, **idea.model_dump()})
    return idea
