from datetime import date, timedelta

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
    return headers


def _trip(headers, title, start=None, end=None):
    payload = {"title": title}
    if start:
        payload["start_date"] = start
    if end:
        payload["end_date"] = end
    resp = client.post("/v1/trips", json=payload, headers=headers)
    assert resp.status_code == 201
    return resp.json()


def test_list_trips_phase_filter(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    t1 = _trip(headers, "Aktuell")
    _trip(headers, "Alt")
    client.post(f"/v1/trips/{t1['id']}/phase", json={"phase": "during"}, headers=headers)
    all_trips = client.get("/v1/trips", headers=headers).json()
    assert len(all_trips) == 2
    during = client.get("/v1/trips", params={"phase": "during"}, headers=headers).json()
    assert [t["title"] for t in during] == ["Aktuell"]
    planning = client.get("/v1/trips", params={"phase": "planning"}, headers=headers).json()
    assert [t["title"] for t in planning] == ["Alt"]


def test_active_trip_prefers_during(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    today = date.today()
    past = _trip(
        headers, "Vergangen",
        start=(today - timedelta(days=20)).isoformat(), end=(today - timedelta(days=10)).isoformat(),
    )
    current = _trip(
        headers, "Jetzt",
        start=(today - timedelta(days=1)).isoformat(), end=(today + timedelta(days=3)).isoformat(),
    )
    _trip(
        headers, "Später",
        start=(today + timedelta(days=30)).isoformat(), end=(today + timedelta(days=40)).isoformat(),
    )
    client.post(f"/v1/trips/{past['id']}/phase", json={"phase": "history"}, headers=headers)
    client.post(f"/v1/trips/{current['id']}/phase", json={"phase": "during"}, headers=headers)
    active = client.get("/v1/trips/active", headers=headers).json()
    assert active["trip"]["title"] == "Jetzt"


def test_active_trip_fallback_to_upcoming(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    today = date.today()
    _trip(
        headers, "Alt",
        start=(today - timedelta(days=20)).isoformat(), end=(today - timedelta(days=10)).isoformat(),
    )
    upcoming = _trip(
        headers, "Nächste",
        start=(today + timedelta(days=3)).isoformat(), end=(today + timedelta(days=8)).isoformat(),
    )
    active = client.get("/v1/trips/active", headers=headers).json()
    assert active["trip"]["id"] == upcoming["id"]


def test_active_trip_none(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    active = client.get("/v1/trips/active", headers=headers).json()
    assert active["trip"] is None


def test_selected_trip_pref_defaults_to_active_then_overridable(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    today = date.today()
    current = _trip(
        headers, "Jetzt",
        start=(today - timedelta(days=1)).isoformat(), end=(today + timedelta(days=3)).isoformat(),
    )
    other = _trip(
        headers, "Planung",
        start=(today + timedelta(days=60)).isoformat(), end=(today + timedelta(days=70)).isoformat(),
    )
    client.post(f"/v1/trips/{current['id']}/phase", json={"phase": "during"}, headers=headers)

    prefs = client.get("/v1/auth/me/prefs", headers=headers).json()
    assert prefs["selected_trip_id"] == current["id"]

    client.put("/v1/auth/me/prefs", json={"selected_trip_id": other["id"]}, headers=headers)
    prefs = client.get("/v1/auth/me/prefs", headers=headers).json()
    assert prefs["selected_trip_id"] == other["id"]


def test_trip_overview_counts(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    trip = _trip(headers, "Rom")
    client.post(
        "/v1/pois",
        json={"name": "Colosseum", "category": "sight", "trip_id": trip["id"]},
        headers=headers,
    )
    client.post(
        f"/v1/trips/{trip['id']}/itinerary",
        json={"date": "2026-07-02", "title": "Colosseum"},
        headers=headers,
    )
    overview = client.get(f"/v1/trips/{trip['id']}/overview", headers=headers).json()
    assert overview["trip"]["title"] == "Rom"
    assert overview["counts"]["poi"] == 1
    assert overview["counts"]["itinerary_item"] == 1
    assert overview["counts"]["expense"] == 0
    assert len(overview["participants"]) == 1
    assert overview["phase_suggestion"] == "planning"
