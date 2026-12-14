from datetime import date, timedelta

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import app

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}


def _setup(fake_db, monkeypatch, tmp_path):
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
    return client.post("/v1/trips", json=payload, headers=headers).json()


def test_home_overview_prio_sections(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    today = date.today()
    old = _trip(headers, "Alt", (today - timedelta(days=30)).isoformat(), (today - timedelta(days=20)).isoformat())
    current = _trip(headers, "Jetzt", (today - timedelta(days=1)).isoformat(), (today + timedelta(days=5)).isoformat())
    _trip(
        headers, "Zukunft",
        (today + timedelta(days=40)).isoformat(), (today + timedelta(days=50)).isoformat(),
    )
    client.post(f"/v1/trips/{old['id']}/phase", json={"phase": "history"}, headers=headers)
    client.post(f"/v1/trips/{current['id']}/phase", json={"phase": "during"}, headers=headers)

    admin_id = next(
        d["_id"].removeprefix("user:") for d in fake_db.docs.values() if d.get("email") == "admin@example.com"
    )
    exp = client.post(
        f"/v1/trips/{current['id']}/expenses",
        json={"title": "Essen", "currency": "EUR", "payer_id": admin_id, "status": "booked"},
        headers=headers,
    ).json()
    client.post(
        f"/v1/expenses/{exp['id']}/items",
        json={"label": "Pasta", "amount": 2000, "consumers": [{"user_id": admin_id, "share": 1.0}]},
        headers=headers,
    )
    client.post(
        f"/v1/trips/{old['id']}/media",
        params={"kind": "photo"},
        files={"file": ("strand.jpg", b"img", "image/jpeg")},
        headers=headers,
    )
    client.post(
        "/v1/ratings",
        json={"trip_id": old["id"], "target_type": "poi", "target_id": "poi:1", "score": 4},
        headers=headers,
    )

    home = client.get("/v1/home", headers=headers).json()
    assert home["active_trip"]["trip"]["title"] == "Jetzt"
    assert home["next_trip"]["trip"]["title"] == "Zukunft"
    assert home["open_debts"] == []
    assert len(home["history"]) == 1
    assert home["history"][0]["trip"]["title"] == "Alt"
    assert home["history"][0]["gallery"][0]["filename"] == "strand.jpg"
    assert home["history"][0]["rating_count"] == 1
    stats = home["stats"]
    assert stats["trips_total"] == 3
    assert stats["trips_completed"] == 1
    assert stats["trips_active"] == 1
    assert stats["spent_per_currency"] == {"EUR": 2000}
    assert stats["media_count"] == 1
    assert home["settings"]["admin_panel_url"] == "/admin/"


def test_home_open_debts(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    import asyncio

    from app.modules.trips import service as trips_service

    trip = _trip(headers, "Rom")
    fake_db.docs["user:friend"] = {
        "_id": "user:friend", "type": "user", "email": "f@x.com", "name": "F",
        "password_hash": "x", "status": "active",
    }
    asyncio.run(trips_service.add_participant("default", trip["id"], "friend", "editor", 1.0))
    admin_id = next(
        d["_id"].removeprefix("user:") for d in fake_db.docs.values() if d.get("email") == "admin@example.com"
    )
    exp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={"title": "Hotel", "currency": "EUR", "payer_id": admin_id, "status": "booked", "split_mode": "whole",
              "consumers": [{"user_id": admin_id, "share": 1}, {"user_id": "friend", "share": 1}]},
        headers=headers,
    ).json()
    client.post(
        f"/v1/expenses/{exp['id']}/items",
        json={
            "label": "Hotel",
            "amount": 10000,
            "consumers": [{"user_id": admin_id, "share": 1}, {"user_id": "friend", "share": 1}],
        },
        headers=headers,
    )
    home = client.get("/v1/home", headers=headers).json()
    assert len(home["open_debts"]) == 1
    debt = home["open_debts"][0]
    assert debt["trip_title"] == "Rom"
    assert debt["settlements"] == [{"from_user": "friend", "to_user": admin_id, "amount": 5000}]
    assert debt["totals"] == {"EUR": 10000}


def test_home_empty(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    home = client.get("/v1/home", headers=headers).json()
    assert home["active_trip"] is None
    assert home["next_trip"] is None
    assert home["open_debts"] == []
    assert home["history"] == []
    assert home["stats"]["trips_total"] == 0
