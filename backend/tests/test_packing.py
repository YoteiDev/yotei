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
    return headers, trip


def _list(headers, trip, name="Koffer"):
    resp = client.post(f"/v1/trips/{trip['id']}/packing-lists", json={"name": name}, headers=headers)
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_full_packing_flow(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    plist = _list(headers, trip)

    lug = client.post(
        f"/v1/packing-lists/{plist['id']}/luggage", json={"name": "Handgepäck"}, headers=headers
    ).json()
    assert lug["name"] == "Handgepäck"

    item = client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={
            "label": "Zahnbürste",
            "category": "hygiene",
            "luggage_id": lug["id"],
            "quantity": 2,
            "notes": "neu kaufen",
            "tasks": ["einpacken", "kontrollieren"],
        },
        headers=headers,
    )
    assert item.status_code == 201, item.text
    item = item.json()
    assert item["checked"] is False
    assert item["tasks"] == ["einpacken", "kontrollieren"]

    checked = client.patch(f"/v1/packing-items/{item['id']}", json={"checked": True}, headers=headers)
    assert checked.status_code == 200
    assert checked.json()["checked"] is True

    open_items = client.get(
        f"/v1/packing-lists/{plist['id']}/items", params={"checked": False}, headers=headers
    ).json()
    assert open_items == []
    by_luggage = client.get(
        f"/v1/packing-lists/{plist['id']}/items", params={"luggage_id": lug["id"]}, headers=headers
    ).json()
    assert len(by_luggage) == 1


def test_invalid_category_rejected(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    plist = _list(headers, trip)
    resp = client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={"label": "X", "category": "waffen"},
        headers=headers,
    )
    assert resp.status_code == 400


def test_categories_endpoint(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    plist = _list(headers, trip)
    client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={"label": "Pass", "category": "dokumente"},
        headers=headers,
    )
    cats = client.get("/v1/packing/categories", headers=headers).json()
    assert "kleidung" in cats["default"]
    assert cats["used"] == ["dokumente"]


def test_viewer_cannot_write_but_can_read(fake_db, monkeypatch):
    import asyncio

    from app.modules.trips import service as trips_service

    headers, trip = _setup(fake_db, monkeypatch)
    fake_db.docs["user:viewer"] = {
        "_id": "user:viewer",
        "type": "user",
        "email": "viewer@example.com",
        "name": "Viewer",
        "password_hash": hash_password("password123"),
        "status": "active",
    }
    fake_db.docs["membership:default:viewer"] = {
        "_id": "membership:default:viewer",
        "type": "membership",
        "instance_id": "default",
        "user_id": "viewer",
        "role": "member",
    }
    asyncio.run(trips_service.add_participant("default", trip["id"], "viewer", "viewer", 1.0))
    viewer_headers = {"Authorization": f"Bearer {create_access_token('viewer')}", **INSTANCE}

    plist = _list(headers, trip)
    resp = client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={"label": "X", "category": "sonstiges"},
        headers=viewer_headers,
    )
    assert resp.status_code == 403
    read = client.get(f"/v1/packing-lists/{plist['id']}/items", headers=viewer_headers)
    assert read.status_code == 200


def test_history_blocks_packing_changes(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    plist = _list(headers, trip)
    client.post(f"/v1/trips/{trip['id']}/phase", json={"phase": "history"}, headers=headers)
    resp = client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={"label": "X", "category": "sonstiges"},
        headers=headers,
    )
    assert resp.status_code == 409
