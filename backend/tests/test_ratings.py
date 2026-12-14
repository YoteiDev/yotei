from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.main import app

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}


def _setup(fake_db, monkeypatch):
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
    token = client.post(
        "/v1/auth/login", json={"email": "admin@example.com", "password": "supersecret1"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}", **INSTANCE}
    trip = client.post("/v1/trips", json={"title": "Rom"}, headers=headers).json()
    return token, headers, trip


def test_create_and_list_rating(fake_db, monkeypatch):
    _token, headers, trip = _setup(fake_db, monkeypatch)
    resp = client.post(
        "/v1/ratings",
        json={
            "trip_id": trip["id"],
            "target_type": "poi",
            "target_id": "poi:colosseum",
            "score": 5,
            "comment": "Wahnsinn",
        },
        headers=headers,
    )
    assert resp.status_code == 201
    assert resp.json()["score"] == 5
    listing = client.get("/v1/ratings", params={"trip_id": trip["id"]}, headers=headers)
    assert len(listing.json()) == 1
    assert listing.json()[0]["target_id"] == "poi:colosseum"


def test_rating_allowed_in_history_phase(fake_db, monkeypatch):
    token, headers, trip = _setup(fake_db, monkeypatch)
    client.post(f"/v1/trips/{trip['id']}/phase", json={"phase": "history"}, headers=headers)
    resp = client.post(
        "/v1/ratings",
        json={"trip_id": trip["id"], "target_id": "poi:1", "score": 4},
        headers=headers,
    )
    assert resp.status_code == 201


def test_rating_score_bounds(fake_db, monkeypatch):
    _token, headers, trip = _setup(fake_db, monkeypatch)
    resp = client.post(
        "/v1/ratings",
        json={"trip_id": trip["id"], "target_id": "poi:1", "score": 9},
        headers=headers,
    )
    assert resp.status_code == 422


def test_rating_forbidden_for_non_participant(fake_db, monkeypatch):
    _token, headers, trip = _setup(fake_db, monkeypatch)
    outsider_id = "outsider"
    fake_db.docs[f"user:{outsider_id}"] = {
        "_id": f"user:{outsider_id}",
        "type": "user",
        "email": "outsider@example.com",
        "name": "Outsider",
        "password_hash": hash_password("password123"),
        "status": "active",
    }
    fake_db.docs[f"membership:default:{outsider_id}"] = {
        "_id": f"membership:default:{outsider_id}",
        "type": "membership",
        "instance_id": "default",
        "user_id": outsider_id,
        "role": "member",
    }
    outsider_headers = {"Authorization": f"Bearer {create_access_token(outsider_id)}", **INSTANCE}
    resp = client.post(
        "/v1/ratings",
        json={"trip_id": trip["id"], "target_id": "poi:1", "score": 3},
        headers=outsider_headers,
    )
    assert resp.status_code == 403
