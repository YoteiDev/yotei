import asyncio

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.modules.auth import service as auth_service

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
    return headers


def _user_token(fake_db, uid, role="member"):
    fake_db.docs[f"user:{uid}"] = {
        "_id": f"user:{uid}", "type": "user", "email": f"{uid}@x.com", "name": uid,
        "password_hash": hash_password("password123"), "status": "active",
    }
    fake_db.docs[f"membership:default:{uid}"] = {
        "_id": f"membership:default:{uid}", "type": "membership",
        "instance_id": "default", "user_id": uid, "role": role,
    }
    return {"Authorization": f"Bearer {create_access_token(uid)}", **INSTANCE}


def test_trip_creation_requires_trip_creator_or_admin(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    member = _user_token(fake_db, "max", role="member")
    guest = _user_token(fake_db, "gerti", role="guest")
    assert client.post("/v1/trips", json={"title": "X"}, headers=member).status_code == 403
    assert client.post("/v1/trips", json={"title": "X"}, headers=guest).status_code == 403
    creator = _user_token(fake_db, "tom", role="trip_creator")
    assert client.post("/v1/trips", json={"title": "X"}, headers=creator).status_code == 201
    assert client.post("/v1/trips", json={"title": "Y"}, headers=headers).status_code == 201


def test_invite_with_trip_creates_participant(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    trip = client.post("/v1/trips", json={"title": "Rom"}, headers=headers).json()
    resp = client.post(
        "/v1/auth/invites",
        json={"email": "neu@example.com", "role": "member", "trip_id": trip["id"], "trip_role": "editor"},
        headers=headers,
    )
    assert resp.status_code == 201
    _invite, raw = asyncio.run(
        auth_service.create_invite(
            "default", "neu@example.com", "member", "admin", trip_id=trip["id"], trip_role="editor"
        )
    )
    client.post(
        "/v1/auth/invites/accept",
        json={"token": raw, "name": "Neu", "password": "password123"},
    )
    participants = client.get(f"/v1/trips/{trip['id']}/participants", headers=headers).json()
    assert any(p["role"] == "editor" for p in participants)
    assert len(participants) == 2


def test_trip_labels_pool(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    client.post("/v1/trips", json={"title": "A", "labels": ["sommer", "familie"]}, headers=headers)
    client.post("/v1/trips", json={"title": "B", "labels": ["sommer", "staedtetrip"]}, headers=headers)
    labels = client.get("/v1/trips/labels", headers=headers).json()["labels"]
    assert labels == ["familie", "sommer", "staedtetrip"]
    trip = client.get("/v1/trips", headers=headers).json()[0]
    assert trip["description"] is None
    updated = client.patch(f"/v1/trips/{trip['id']}", json={"description": "Kurztext"}, headers=headers)
    assert updated.json()["description"] == "Kurztext"


def test_poi_from_idea_and_reuse_across_trips(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    trip1 = client.post("/v1/trips", json={"title": "Alt"}, headers=headers).json()
    trip2 = client.post("/v1/trips", json={"title": "Neu"}, headers=headers).json()
    idea = client.post(
        "/v1/ideas/ingest", json={"url": "https://example.com/hotel-x"}, headers=headers
    )
    idea_id = idea.json()["id"]
    poi = client.post(
        f"/v1/pois/from-idea/{idea_id}",
        json={
            "name": "Hotel X", "category": "hotel", "country": "IT", "city": "Rom",
            "trip_ids": [trip1["id"], trip2["id"]],
        },
        headers=headers,
    )
    assert poi.status_code == 201, poi.text
    poi = poi.json()
    assert poi["link"] == "https://example.com/hotel-x"
    assert set(poi["trip_ids"]) == {trip1["id"], trip2["id"]}
    ideas = [d for d in fake_db.docs.values() if d.get("type") == "idea"]
    assert ideas[0]["status"] == "assigned" and ideas[0]["poi_id"] == poi["id"]
    listed = client.get("/v1/pois", params={"trip_id": trip2["id"]}, headers=headers).json()
    assert len(listed) == 1


def test_poi_parent_must_be_place(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    hotel = client.post(
        "/v1/pois",
        json={"name": "H", "category": "hotel", "country": "IT", "city": "Rom"},
        headers=headers,
    ).json()
    resp = client.post(
        "/v1/pois",
        json={
            "name": "Zimmer", "category": "hotel", "country": "IT", "city": "Rom",
            "parent_id": hotel["id"],
        },
        headers=headers,
    )
    assert resp.status_code == 400


def test_flight_v2_fields(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    trip = client.post("/v1/trips", json={"title": "Rom"}, headers=headers).json()
    resp = client.post(
        f"/v1/trips/{trip['id']}/flights",
        json={
            "segments": [
                {"origin": "BER", "destination": "FCO", "departure": "2026-07-01T08:00", "arrival": "2026-07-01T10:30"}
            ],
            "international": True,
            "airline": "Ryanair",
            "ticket_type": "Economy",
            "lounge_access": False,
            "documents": ["media:abc"],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    flight = resp.json()
    assert flight["international"] is True
    assert flight["airline"] == "Ryanair"
    assert flight["documents"] == ["media:abc"]
