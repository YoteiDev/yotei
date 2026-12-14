from fastapi.testclient import TestClient

from app.core.config import settings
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
    return headers, trip


def test_appointment_crud_and_filters(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    a1 = client.post(
        f"/v1/trips/{trip['id']}/appointments",
        json={"title": "Museum", "start": "2026-07-02T10:00", "kind": "ticket", "location": "Via dei Fori"},
        headers=headers,
    ).json()
    client.post(
        f"/v1/trips/{trip['id']}/appointments",
        json={"title": "Abendessen", "start": "2026-07-03T19:30", "kind": "general"},
        headers=headers,
    )
    listed = client.get(f"/v1/trips/{trip['id']}/appointments", headers=headers).json()
    assert [a["title"] for a in listed] == ["Museum", "Abendessen"]
    tickets = client.get(
        f"/v1/trips/{trip['id']}/appointments", params={"kind": "ticket"}, headers=headers
    ).json()
    assert len(tickets) == 1
    ranged = client.get(
        f"/v1/trips/{trip['id']}/appointments",
        params={"frm": "2026-07-03T00:00", "to": "2026-07-04T00:00"},
        headers=headers,
    ).json()
    assert [a["title"] for a in ranged] == ["Abendessen"]

    done = client.patch(f"/v1/appointments/{a1['id']}", json={"done": True}, headers=headers)
    assert done.json()["done"] is True
    client.delete(f"/v1/appointments/{a1['id']}", headers=headers)
    assert client.get(f"/v1/trips/{trip['id']}/appointments", headers=headers).json()[0]["title"] == "Abendessen"


def test_global_overview_across_trips(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    trip2 = client.post("/v1/trips", json={"title": "Berlin"}, headers=headers).json()
    client.post(
        f"/v1/trips/{trip['id']}/appointments",
        json={"title": "Rom Termin", "start": "2026-07-05T09:00"},
        headers=headers,
    )
    client.post(
        f"/v1/trips/{trip2['id']}/appointments",
        json={"title": "Berlin Termin", "start": "2026-08-01T09:00"},
        headers=headers,
    )
    all_appts = client.get("/v1/appointments", headers=headers).json()
    assert [a["title"] for a in all_appts] == ["Rom Termin", "Berlin Termin"]


def test_stay_creates_checkin_checkout_appointments(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    poi = client.post(
        "/v1/pois",
        json={
            "name": "Hotel Artemide",
            "category": "hotel",
            "country": "IT",
            "city": "Rom",
            "address": "Via Nazionale",
            "trip_ids": [trip["id"]],
        },
        headers=headers,
    ).json()
    client.post(
        f"/v1/trips/{trip['id']}/stays",
        json={"poi_id": poi["id"], "check_in": "2026-07-01T15:00", "check_out": "2026-07-05T11:00"},
        headers=headers,
    )
    appts = client.get(f"/v1/trips/{trip['id']}/appointments", headers=headers).json()
    kinds = sorted(a["kind"] for a in appts)
    assert kinds == ["checkin", "checkout"]
    checkin = next(a for a in appts if a["kind"] == "checkin")
    assert checkin["start"] == "2026-07-01T15:00"
    assert checkin["ref_type"] == "stay"


def test_flight_creates_ticket_appointment(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    client.post(
        f"/v1/trips/{trip['id']}/flights",
        json={
            "segments": [
                {"origin": "BER", "destination": "FCO", "departure": "2026-07-01T08:00", "arrival": "2026-07-01T10:30"}
            ],
            "confirmation": "XYZ789",
        },
        headers=headers,
    )
    appts = client.get(
        f"/v1/trips/{trip['id']}/appointments", params={"kind": "ticket"}, headers=headers
    ).json()
    assert len(appts) == 1
    assert "BER" in appts[0]["title"]
    assert appts[0]["notes"] == "XYZ789"


def test_history_blocks_appointment_changes(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    client.post(f"/v1/trips/{trip['id']}/phase", json={"phase": "history"}, headers=headers)
    resp = client.post(
        f"/v1/trips/{trip['id']}/appointments",
        json={"title": "X", "start": "2026-07-02T10:00"},
        headers=headers,
    )
    assert resp.status_code == 409
