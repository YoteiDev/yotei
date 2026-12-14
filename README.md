# Yotei

Vacation planning and management app (WIP).

## Stack

- **Backend:** FastAPI (Python) + CouchDB (rein intern; Sync über FastAPI-Gateway, offline-first via CouchDB Lite)
- **Frontend:** Flutter (Android / iOS), dark mode by default
- **Adminpanel:** FastAPI + Jinja2 + Tabler.io (self-hosted, Assets lokal vendored) auf `/admin`
- **Auth:** einladungsbasiert (kein offenes Registrieren) — Argon2 + JWT; erster Admin via `BOOTSTRAP_TOKEN`
- **Deployment:** self-hosted via Docker Compose

## Layout

- `backend/` — FastAPI app, modular: `app/modules/*` (auth, trips, ideas, sync, admin, adminpanel), Plugin-Registry in `app/core/plugins.py`
- `frontend/` — Flutter app
- `docs/architecture.md` — Architekturentscheidungen
- `.github/workflows/` — CI/CD (Backend, Docker, Frontend, Branch-Namen, Release)
- Branch-Schema: `<MajorVersion>/<FunctionBlock>/<SubFunctionBlock>` (siehe `CONTRIBUTING.md`)

## Quickstart

```bash
docker compose up --build
# API + OpenAPI docs: http://localhost:8000/docs
# Adminpanel: http://localhost:8000/admin (erster Admin via BOOTSTRAP_TOKEN, siehe docs)
```

## Tests

```bash
cd backend
pip install -e ".[dev]"
ruff check .
pytest
```
