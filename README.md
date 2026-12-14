# Yotei

Vacation planning and management app (WIP).

## Stack

- **Backend:** FastAPI (Python) + CouchDB (document store; offline-first sync via CouchDB Lite)
- **Frontend:** Flutter (Android / iOS), dark mode by default
- **Deployment:** self-hosted via Docker Compose

## Layout

- `backend/` — FastAPI app, modular: domain routers in `app/modules/*`, plugin registry in `app/core/plugins.py` (plugins live in `app/plugins_impl/*`)
- `frontend/` — Flutter app skeleton
- `docs/` — architecture decisions and runbooks

## Quickstart

```bash
docker compose up --build
# API + OpenAPI docs: http://localhost:8000/docs
# CouchDB (internal network only): http://localhost:5984/_utils
```

## Tests

```bash
cd backend
pip install -e ".[dev]"
pytest
```
