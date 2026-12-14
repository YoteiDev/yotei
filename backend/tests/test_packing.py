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


def test_multiple_passes_per_list(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    plist = _list(headers, trip, name="Technik")
    hin = client.post(
        f"/v1/packing-lists/{plist['id']}/passes", json={"name": "Hinreise"}, headers=headers
    ).json()
    rueck = client.post(
        f"/v1/packing-lists/{plist['id']}/passes", json={"name": "Rückreise"}, headers=headers
    ).json()
    passes = client.get(f"/v1/packing-lists/{plist['id']}/passes", headers=headers).json()
    assert [p["name"] for p in passes] == ["Hinreise", "Rückreise"]

    item = client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={"label": "Ladekabel", "category": "elektronik"},
        headers=headers,
    ).json()

    client.patch(
        f"/v1/packing-items/{item['id']}", json={"checked": True, "pass_id": hin["id"]}, headers=headers
    )

    hin_items = client.get(
        f"/v1/packing-lists/{plist['id']}/items", params={"pass_id": hin["id"]}, headers=headers
    ).json()
    assert hin_items[0]["checked"] is True
    rueck_items = client.get(
        f"/v1/packing-lists/{plist['id']}/items", params={"pass_id": rueck["id"]}, headers=headers
    ).json()
    assert rueck_items[0]["checked"] is False

    mid_trip = client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={"label": "Powerbank (während Reise gekauft)", "category": "elektronik"},
        headers=headers,
    ).json()
    for pass_id in (hin["id"], rueck["id"]):
        items = client.get(
            f"/v1/packing-lists/{plist['id']}/items", params={"pass_id": pass_id}, headers=headers
        ).json()
        labels = {i["label"] for i in items}
        assert "Powerbank (während Reise gekauft)" in labels
        assert next(i for i in items if i["id"] == mid_trip["id"])["checked"] is False

    filtered = client.get(
        f"/v1/packing-lists/{plist['id']}/items",
        params={"pass_id": hin["id"], "checked": True},
        headers=headers,
    ).json()
    assert [i["label"] for i in filtered] == ["Ladekabel"]


def test_pass_must_belong_to_list(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    plist = _list(headers, trip)
    item = client.post(
        f"/v1/packing-lists/{plist['id']}/items",
        json={"label": "X", "category": "sonstiges"},
        headers=headers,
    ).json()
    resp = client.patch(
        f"/v1/packing-items/{item['id']}",
        json={"checked": True, "pass_id": "packing_pass:nonexistent"},
        headers=headers,
    )
    assert resp.status_code == 404
