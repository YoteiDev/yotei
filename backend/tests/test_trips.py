from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.modules.trips import service
from app.modules.trips.schemas import TripPhase

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}


def _admin_token(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "bootstrap_token", "bootstrap-secret")
    client.post(
        "/v1/auth/bootstrap",
        json={
            "bootstrap_token": "bootstrap-secret",
            "instance_id": "default",
            "email": "admin@example.com",
            "name": "Admin",
            "password": "supersecret1",
        },
    )
    resp = client.post("/v1/auth/login", json={"email": "admin@example.com", "password": "supersecret1"})
    return resp.json()["access_token"]


def _headers(token):
    return {"Authorization": f"Bearer {token}", **INSTANCE}


def _make_user(fake_db, email, role="member"):
    user_id = email.split("@")[0]
    fake_db.docs[f"user:{user_id}"] = {
        "_id": f"user:{user_id}",
        "type": "user",
        "email": email,
        "name": user_id,
        "password_hash": hash_password("password123"),
        "status": "active",
    }
    fake_db.docs[f"membership:default:{user_id}"] = {
        "_id": f"membership:default:{user_id}",
        "type": "membership",
        "instance_id": "default",
        "user_id": user_id,
        "role": role,
    }
    return create_access_token(user_id)


def _create_trip(token, title="Rom 2026", start=None, end=None):
    payload = {"title": title}
    if start:
        payload["start_date"] = start
    if end:
        payload["end_date"] = end
    resp = client.post("/v1/trips", json=payload, headers=_headers(token))
    assert resp.status_code == 201
    return resp.json()


def test_create_trip_creates_owner_participant(fake_db, monkeypatch):
    token = _admin_token(fake_db, monkeypatch)
    trip = _create_trip(token)
    assert trip["phase"] == "planning"
    resp = client.get(f"/v1/trips/{trip['id']}/participants", headers=_headers(token))
    assert resp.status_code == 200
    participants = resp.json()
    assert len(participants) == 1
    assert participants[0]["role"] == "owner"


def test_list_trips_instance_scoped(fake_db, monkeypatch):
    token = _admin_token(fake_db, monkeypatch)
    _create_trip(token, title="A")
    _create_trip(token, title="B")
    resp = client.get("/v1/trips", headers=_headers(token))
    assert len(resp.json()) == 2
    resp = client.get("/v1/trips", headers={"Authorization": f"Bearer {token}", "X-Instance-ID": "other"})
    assert resp.json() == []


def test_suggested_phase_pure():
    today = date(2026, 6, 10)
    assert service.suggested_phase("2026-07-01", "2026-07-10", today) == TripPhase.PLANNING
    assert service.suggested_phase("2026-06-13", "2026-06-20", today) == TripPhase.PRE_TRIP
    assert service.suggested_phase("2026-06-08", "2026-06-20", today) == TripPhase.DURING
    assert service.suggested_phase("2026-06-01", "2026-06-10", today) == TripPhase.PRE_RETURN
    assert service.suggested_phase("2026-06-01", "2026-06-09", today) == TripPhase.HISTORY
    assert service.suggested_phase(None, None, today) == TripPhase.PLANNING


def test_phase_change_writes_audit(fake_db, monkeypatch):
    token = _admin_token(fake_db, monkeypatch)
    trip = _create_trip(token)
    resp = client.post(
        f"/v1/trips/{trip['id']}/phase",
        json={"phase": "pre_trip"},
        headers=_headers(token),
    )
    assert resp.status_code == 200
    assert resp.json()["phase"] == "pre_trip"
    audits = [d for d in fake_db.docs.values() if d.get("type") == "audit_log"]
    assert any(a["action"] == "trip.phase_changed" for a in audits)


def test_phase_change_forbidden_for_viewer(fake_db, monkeypatch):
    admin_token = _admin_token(fake_db, monkeypatch)
    trip = _create_trip(admin_token)
    viewer_token = _make_user(fake_db, "viewer@example.com")
    import asyncio

    asyncio.run(service.add_participant("default", trip["id"], "viewer", "viewer", 1.0))
    resp = client.post(
        f"/v1/trips/{trip['id']}/phase",
        json={"phase": "during"},
        headers=_headers(viewer_token),
    )
    assert resp.status_code == 403


def test_editor_can_manage_participants(fake_db, monkeypatch):
    admin_token = _admin_token(fake_db, monkeypatch)
    trip = _create_trip(admin_token)
    editor_token = _make_user(fake_db, "editor@example.com")
    import asyncio

    asyncio.run(service.add_participant("default", trip["id"], "editor", "editor", 1.0))
    resp = client.post(
        f"/v1/trips/{trip['id']}/participants",
        json={"user_id": "someone", "role": "viewer"},
        headers=_headers(editor_token),
    )
    assert resp.status_code == 201
    assert resp.json()["role"] == "viewer"


def test_history_blocks_trip_update(fake_db, monkeypatch):
    token = _admin_token(fake_db, monkeypatch)
    trip = _create_trip(token)
    client.post(f"/v1/trips/{trip['id']}/phase", json={"phase": "history"}, headers=_headers(token))
    resp = client.patch(f"/v1/trips/{trip['id']}", json={"title": "Neu"}, headers=_headers(token))
    assert resp.status_code == 409


def test_auto_advance_moves_forward_only(fake_db, monkeypatch):
    token = _admin_token(fake_db, monkeypatch)
    start = (date.today() + timedelta(days=3)).isoformat()
    end = (date.today() + timedelta(days=10)).isoformat()
    trip = _create_trip(token, start=start, end=end)
    resp = client.post("/v1/trips/phases/auto-advance", headers=_headers(token))
    assert resp.status_code == 200
    body = resp.json()
    assert body["advanced"] == 1
    assert body["changes"][0]["to"] == "pre_trip"
    updated = client.get(f"/v1/trips/{trip['id']}", headers=_headers(token)).json()
    assert updated["phase"] == "pre_trip"
