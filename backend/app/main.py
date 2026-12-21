from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from .core import couch
from .core.config import settings
from .core.plugins import load_plugins
from .modules.admin.router import router as admin_router
from .modules.adminpanel.router import router as adminpanel_router
from .modules.appointments.router import router as appointments_router
from .modules.auth.router import router as auth_router
from .modules.expenses.router import router as expenses_router
from .modules.home.router import router as home_router
from .modules.ideas.router import router as ideas_router
from .modules.media.router import router as media_router
from .modules.packing.router import router as packing_router
from .modules.places.router import router as places_router
from .modules.plugins.router import router as plugins_router
from .modules.ratings.router import router as ratings_router
from .modules.sync.router import router as sync_router
from .modules.trips.router import router as trips_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    await couch.db.ensure_db(settings.couchdb_db)
    yield


app = FastAPI(title=settings.app_name, lifespan=lifespan)


@app.get("/health")
async def health() -> dict:
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
async def root() -> RedirectResponse:
    # Base-URL im Browser -> Admin-Login (statt 404/JSON-Fehler)
    return RedirectResponse("/admin/login", status_code=303)


@app.get("/.well-known/assetlinks.json")
async def assetlinks() -> dict:
    # Digital Asset Links für Android-Passkeys (WebAuthn)
    fps = [f.strip().upper() for f in settings.android_sha256_fingerprints.split(",") if f.strip()]
    statements = [
        {
            "relation": ["delegate_permission/common.handle_all_urls"],
            "target": {
                "namespace": "android_app",
                "package_name": settings.android_package_name,
                "sha256_cert_fingerprints": fps,
            },
        }
    ]
    return {"asset_statements": statements}


app.include_router(appointments_router)
app.include_router(auth_router)
app.include_router(trips_router)
app.include_router(expenses_router)
app.include_router(home_router)
app.include_router(ideas_router)
app.include_router(packing_router)
app.include_router(media_router)
app.include_router(places_router)
app.include_router(plugins_router)
app.include_router(ratings_router)
app.include_router(sync_router)
app.include_router(admin_router)
app.include_router(adminpanel_router)
app.mount("/static", StaticFiles(directory="app/static"), name="static")
if settings.storage_backend == "local":
    Path(settings.storage_dir).mkdir(parents=True, exist_ok=True)
    app.mount("/media", StaticFiles(directory=settings.storage_dir), name="media")
load_plugins(app)
