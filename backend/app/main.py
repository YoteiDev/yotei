from contextlib import asynccontextmanager

from fastapi import FastAPI

from .core.config import settings
from .core.couch import ensure_db
from .core.plugins import load_plugins
from .modules.admin.router import router as admin_router
from .modules.ideas.router import router as ideas_router
from .modules.trips.router import router as trips_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await ensure_db(settings.couchdb_db)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


app.include_router(trips_router)
app.include_router(ideas_router)
app.include_router(admin_router)
load_plugins(app)
