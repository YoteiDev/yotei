"""End-to-end process test: full trip lifecycle with data-quality invariants.

Simulates: bootstrap -> invite -> trip -> participants -> phases -> POI/stay/flight
-> itinerary -> packing -> expenses -> settlement -> history (ratings) -> media.
Asserts consistency invariants at each step so regressions are caught before frontend work.
"""

import asyncio
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app
from app.modules.auth import service as auth_service
from app.modules.trips import service as trips_service

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}


@pytest.fixture
def scenario(fake_db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "bootstrap_token", "bootstrap-secret")
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "storage"))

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
    admin_token = client.post(
        "/v1/auth/login", json={"email": "admin@example.com", "password": "supersecret1"}
    ).json()["access_token"]
    admin_headers = {"Authorization": f"Bearer {admin_token}", **INSTANCE}
    admin_doc = next(d for d in fake_db.docs.values() if d.get("email") == "admin@example.com")
    admin_id = admin_doc["_id"].removeprefix("user:")

    _invite, raw_token = asyncio.run(
        auth_service.create_invite("default", "friend@example.com", "member", created_by=admin_id)
    )
    client.post(
        "/v1/auth/invites/accept",
        json={"token": raw_token, "name": "Friend", "password": "password123"},
    )
    friend_token = client.post(
        "/v1/auth/login", json={"email": "friend@example.com", "password": "password123"}
    ).json()["access_token"]
    friend_headers = {"Authorization": f"Bearer {friend_token}", **INSTANCE}
    friend_id = next(
        d["_id"].removeprefix("user:")
        for d in fake_db.docs.values()
        if d.get("type") == "user" and d.get("email") == "friend@example.com"
    )
    asyncio.run(trips_service.add_participant("default", "trip:e2e", friend_id, "editor", 1.0))

    today = date.today()
    trip = client.post(
        "/v1/trips",
        json={
            "title": "E2E Rom",
            "start_date": (today + timedelta(days=3)).isoformat(),
            "end_date": (today + timedelta(days=10)).isoformat(),
        },
        headers=admin_headers,
    ).json()
    asyncio.run(trips_service.add_participant("default", trip["id"], friend_id, "editor", 1.0))
    return {
        "fake_db": fake_db,
        "admin": admin_headers,
        "friend": friend_headers,
        "admin_id": admin_id,
        "friend_id": friend_id,
        "trip": trip,
    }


def test_no_open_registration():
    paths = client.get("/openapi.json").json()["paths"]
    assert not any("register" in p.lower() for p in paths)


def test_full_trip_lifecycle_and_invariants(scenario):
    fake_db, admin, friend, admin_id, friend_id, trip = (
        scenario["fake_db"], scenario["admin"], scenario["friend"],
        scenario["admin_id"], scenario["friend_id"], scenario["trip"],
    )
    trip_id = trip["id"]

    advance = client.post("/v1/trips/phases/auto-advance", headers=admin).json()
    assert any(c["trip_id"] == trip_id and c["to"] == "pre_trip" for c in advance["changes"])

    poi = client.post(
        "/v1/pois",
        json={
            "name": "Hotel Artemide",
            "category": "hotel",
            "country": "IT",
            "city": "Rom",
            "address": "Via Nazionale 22",
            "trip_ids": [trip_id],
            "details": {"accommodation_type": "Hotel", "price_range": 3, "amenities": ["WLAN"]},
        },
        headers=admin,
    ).json()
    stay = client.post(
        f"/v1/trips/{trip_id}/stays",
        json={
            "poi_id": poi["id"], "check_in": "2026-07-01T15:00", "check_out": "2026-07-05T11:00",
            "confirmation": "HTL-1", "price": 40000, "currency": "EUR", "create_expense": True,
        },
        headers=admin,
    ).json()
    assert stay["expense_id"]

    client.post(
        f"/v1/trips/{trip_id}/flights",
        json={
            "segments": [
                {"origin": "BER", "destination": "FCO", "departure": "2026-07-01T08:00", "arrival": "2026-07-01T10:30"}
            ],
            "price": 9900, "currency": "EUR", "create_expense": True,
        },
        headers=admin,
    )

    itinerary = [("Abflug", "2026-07-01T08:00"), ("Check-in", "2026-07-01T15:00"), ("Colosseum", "2026-07-02T10:00")]
    for title, t in itinerary:
        client.post(
            f"/v1/trips/{trip_id}/itinerary",
            json={"date": t[:10], "time": t[11:], "title": title},
            headers=admin,
        )

    plist = client.post(f"/v1/trips/{trip_id}/packing-lists", json={"name": "Technik"}, headers=admin).json()
    p_pass = client.post(f"/v1/packing-lists/{plist['id']}/passes", json={"name": "Hinreise"}, headers=admin).json()
    item = client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={"label": "Ladekabel", "category": "elektronik"},
        headers=admin,
    ).json()
    client.patch(f"/v1/packing-items/{item['id']}", json={"checked": True, "pass_id": p_pass["id"]}, headers=admin)

    dinner = client.post(
        f"/v1/trips/{trip_id}/expenses",
        json={
            "title": "Pasta", "location": "Trattoria", "currency": "EUR", "payer_id": friend_id,
            "status": "booked", "category": "restaurant",
        },
        headers=friend,
    ).json()
    client.post(
        f"/v1/expenses/{dinner['id']}/items",
        json={
            "label": "Pasta",
            "amount": 3000,
            "consumers": [{"user_id": admin_id, "share": 1}, {"user_id": friend_id, "share": 1}],
        },
        headers=friend,
    )

    summary = client.get(f"/v1/trips/{trip_id}/expenses/summary", headers=admin).json()
    assert summary["totals"]["EUR"] == 52900
    balances = {b["user_id"]: b["balance"] for b in summary["balances"]["EUR"]}
    assert balances[admin_id] == 23450
    assert balances[friend_id] == -23450
    assert sum(b["balance"] for b in summary["balances"]["EUR"]) == 0

    client.post(
        f"/v1/trips/{trip_id}/settlements",
        json={"from_user": friend_id, "to_user": admin_id, "amount": 23450, "currency": "EUR"},
        headers=admin,
    )
    summary = client.get(f"/v1/trips/{trip_id}/expenses/summary", headers=admin).json()
    assert all(b["balance"] == 0 for b in summary["balances"]["EUR"])

    appts = client.get(f"/v1/trips/{trip_id}/appointments", headers=admin).json()
    kinds = {a["kind"] for a in appts}
    assert {"checkin", "checkout", "ticket"} <= kinds

    client.post(f"/v1/trips/{trip_id}/phase", json={"phase": "history"}, headers=admin)
    rating = client.post(
        "/v1/ratings",
        json={"trip_id": trip_id, "target_type": "poi", "target_id": poi["id"], "score": 5, "comment": "top"},
        headers=friend,
    )
    assert rating.status_code == 201
    assert client.patch(f"/v1/trips/{trip_id}", json={"title": "x"}, headers=admin).status_code == 409

    media = client.post(
        f"/v1/trips/{trip_id}/media",
        params={"kind": "photo"},
        files={"file": ("strand.jpg", b"jpeg", "image/jpeg")},
        headers=admin,
    ).json()
    assert media["url"].startswith("/media/")

    all_docs = list(fake_db.docs.values())
    assert all(d.get("instance_id") == "default" for d in all_docs if d.get("type") not in ("user",))
    audit_actions = {d["action"] for d in all_docs if d.get("type") == "audit_log"}
    assert {"trip.created", "trip.phase_auto_advanced", "expense.created"} <= audit_actions
    expense_docs = [d for d in all_docs if d.get("type") == "expense"]
    assert all(d.get("status") in ("draft", "booked", "voided") for d in expense_docs)


def test_expense_ledger_stays_append_only(scenario):
    paths = client.get("/openapi.json").json()["paths"]
    for path, methods in paths.items():
        if "expense" in path and "summary" not in path and "categories" not in path:
            assert "patch" not in methods and "delete" not in methods
