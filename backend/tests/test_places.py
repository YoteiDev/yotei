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


def _poi(headers, trip, name="Colosseum", category="sight"):
    resp = client.post(
        "/v1/pois",
        json={
            "name": name,
            "category": category,
            "country": "IT",
            "city": "Rom",
            "address": "Piazza del Colosseo",
            "latitude": 41.89,
            "longitude": 12.49,
            "trip_ids": [trip["id"]],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


def test_poi_crud_and_stable_id(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    poi = _poi(headers, trip)
    assert poi["type"] == "poi"
    got = client.get(f"/v1/pois/{poi['id']}", headers=headers).json()
    assert got["name"] == "Colosseum"
    updated = client.patch(
        f"/v1/pois/{poi['id']}",
        json={"visited": True, "details": {"photo_spot": True}},
        headers=headers,
    )
    assert updated.status_code == 200
    assert updated.json()["visited"] is True
    assert updated.json()["details"]["photo_spot"] is True
    note = client.post(f"/v1/pois/{poi['id']}/notes", json={"text": "Tickets vorab"}, headers=headers)
    assert note.json()["notes"][0]["text"] == "Tickets vorab"
    assert note.json()["notes"][0]["created_at"]
    listed = client.get("/v1/pois", params={"trip_id": trip["id"], "visited": True}, headers=headers).json()
    assert len(listed) == 1
    all_pois = client.get("/v1/pois", headers=headers).json()
    assert len(all_pois) == 1


def test_stay_with_expense_link(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    poi = _poi(headers, trip, name="Hotel Artemide", category="hotel")
    stay = client.post(
        f"/v1/trips/{trip['id']}/stays",
        json={
            "poi_id": poi["id"],
            "check_in": "2026-07-01T15:00",
            "check_out": "2026-07-05T11:00",
            "confirmation": "ABC123",
            "price": 40000,
            "currency": "EUR",
            "create_expense": True,
        },
        headers=headers,
    )
    assert stay.status_code == 201, stay.text
    stay = stay.json()
    assert stay["expense_id"]
    expenses = client.get(f"/v1/trips/{trip['id']}/expenses", headers=headers).json()
    assert len(expenses) == 1
    assert expenses[0]["category"] == "hotel"
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    assert summary["totals"] == {"EUR": 40000}


def test_flight_create_and_list(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    resp = client.post(
        f"/v1/trips/{trip['id']}/flights",
        json={
            "segments": [
                {
                    "origin": "BER",
                    "destination": "FCO",
                    "departure": "2026-07-01T08:00",
                    "arrival": "2026-07-01T10:30",
                    "flight_number": "FR123",
                }
            ],
            "confirmation": "XYZ",
            "price": 9900,
            "currency": "EUR",
            "create_expense": True,
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    flight = resp.json()
    assert flight["expense_id"]
    flights = client.get(f"/v1/trips/{trip['id']}/flights", headers=headers).json()
    assert len(flights) == 1
    assert flights[0]["segments"][0]["flight_number"] == "FR123"


def test_itinerary_sorted_and_reorder(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    poi = _poi(headers, trip)
    for title, time in [("Frühstück", "08:00"), ("Colosseum", "10:00"), ("Abendessen", None)]:
        resp = client.post(
            f"/v1/trips/{trip['id']}/itinerary",
            json={
                "date": "2026-07-02",
                "time": time,
                "title": title,
                "ref_type": "poi",
                "ref_id": poi["id"].split(":", 1)[1],
            },
            headers=headers,
        )
        assert resp.status_code == 201, resp.text
    items = client.get(f"/v1/trips/{trip['id']}/itinerary", params={"date": "2026-07-02"}, headers=headers).json()
    assert [i["title"] for i in items] == ["Frühstück", "Colosseum", "Abendessen"]
    moved = client.patch(f"/v1/itinerary/{items[1]['id']}", json={"time": "07:00"}, headers=headers)
    assert moved.status_code == 200
    items = client.get(f"/v1/trips/{trip['id']}/itinerary", params={"date": "2026-07-02"}, headers=headers).json()
    assert [i["title"] for i in items] == ["Colosseum", "Frühstück", "Abendessen"]


def test_itinerary_blocked_in_history(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    client.post(f"/v1/trips/{trip['id']}/phase", json={"phase": "history"}, headers=headers)
    resp = client.post(
        f"/v1/trips/{trip['id']}/itinerary",
        json={"date": "2026-07-02", "title": "X"},
        headers=headers,
    )
    assert resp.status_code == 409


def test_transit_link_generation(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    poi_a = _poi(headers, trip, name="Hotel", category="hotel")
    poi_b = _poi(headers, trip, name="Colosseum", category="sight")
    resp = client.get(
        f"/v1/trips/{trip['id']}/transit",
        params={"from_ref": poi_a["id"], "to_ref": poi_b["id"], "mode": "transit"},
        headers=headers,
    )
    assert resp.status_code == 200, resp.text
    link = resp.json()
    assert "google.com/maps/dir" in link["url"]
    assert "travelmode=transit" in link["url"]
    assert "41.89" in link["url"]


def test_itinerary_item_end_date_roundtrip(fake_db, monkeypatch, tmp_path):
    from app.core.security import create_access_token, hash_password
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "s"))
    fake_db.docs["user:u1"] = {"_id": "user:u1", "type": "user", "email": "a@b.c", "name": "A",
                              "password_hash": hash_password("supersecret1"), "status": "active"}
    fake_db.docs["membership:default:u1"] = {"_id": "membership:default:u1", "type": "membership",
                                              "instance_id": "default", "user_id": "u1", "role": "admin"}
    h = {"Authorization": f"Bearer {create_access_token('u1')}", "X-Instance-ID": "default"}
    trip = client.post("/v1/trips", json={"title": "T"}, headers=h).json()
    r = client.post(f"/v1/trips/{trip['id']}/itinerary", json={
        "date": "2026-07-01", "end_date": "2026-07-03", "time": "10:00", "title": "Hotel",
    }, headers=h)
    assert r.status_code == 201 and r.json()["end_date"] == "2026-07-03"
    items = client.get(f"/v1/trips/{trip['id']}/itinerary", headers=h).json()
    assert items[0]["end_date"] == "2026-07-03"


def test_itinerary_ref_id_with_prefix(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    poi = _poi(headers, trip)
    resp = client.post(
        f"/v1/trips/{trip['id']}/itinerary",
        json={"date": "2026-07-02", "title": "Colosseum", "ref_type": "poi", "ref_id": poi["id"]},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    assert resp.json()["ref_id"] == poi["id"].split(":", 1)[1]


def test_poi_from_idea_minimal_payload(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    fake_db.docs["idea:i1"] = {
        "_id": "idea:i1", "type": "idea", "instance_id": "default",
        "title": "Eiffelturm", "url": "https://example.com/eiffel",
    }
    resp = client.post("/v1/pois/from-idea/idea:i1", json={"trip_ids": [trip["id"]]}, headers=headers)
    assert resp.status_code == 201, resp.text
    body = resp.json()
    assert body["name"] == "Eiffelturm"
    assert body["country"] == "Unbekannt"
    idea = fake_db.docs["idea:i1"]
    assert idea["status"] == "assigned" and idea["poi_id"] == body["id"]


def test_place_hierarchy_validates_and_clears_parent(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    place = _poi(headers, trip, name="Rom", category="city")
    resp = client.post(
        "/v1/pois",
        json={
            "name": "Colosseum",
            "category": "sight",
            "country": "IT",
            "city": "Rom",
            "parent_id": place["id"],
            "trip_ids": [trip["id"]],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    child = resp.json()
    assert child["parent_id"] == place["id"]

    invalid = client.post(
        "/v1/pois",
        json={
            "name": "Invalid",
            "category": "restaurant",
            "country": "IT",
            "city": "Rom",
            "parent_id": child["id"],
            "trip_ids": [trip["id"]],
        },
        headers=headers,
    )
    assert invalid.status_code == 400

    blocked = client.patch(f"/v1/pois/{place['id']}", json={"category": "sight"}, headers=headers)
    assert blocked.status_code == 400
    cleared = client.patch(f"/v1/pois/{child['id']}", json={"parent_id": None}, headers=headers)
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["parent_id"] is None


def test_itinerary_kind_end_time_and_clearing(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    place = _poi(headers, trip, name="Rom", category="place")
    poi = client.post(
        "/v1/pois",
        json={
            "name": "Colosseum",
            "category": "sight",
            "country": "IT",
            "city": "Rom",
            "parent_id": place["id"],
            "trip_ids": [trip["id"]],
        },
        headers=headers,
    ).json()
    resp = client.post(
        f"/v1/trips/{trip['id']}/itinerary",
        json={
            "date": "2026-07-02",
            "time": "10:00",
            "end_time": "11:30",
            "title": "Colosseum",
            "kind": "optional",
            "ref_type": "poi",
            "ref_id": poi["id"],
        },
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    item = resp.json()
    assert item["kind"] == "optional"
    assert item["end_time"] == "11:30"

    invalid = client.patch(
        f"/v1/itinerary/{item['id']}", json={"end_time": "09:00"}, headers=headers
    )
    assert invalid.status_code == 400
    cleared = client.patch(
        f"/v1/itinerary/{item['id']}",
        json={"kind": "item", "end_time": None, "notes": None},
        headers=headers,
    )
    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["end_time"] is None
    assert cleared.json()["kind"] == "item"


def test_delete_poi_detaches_children_and_itinerary_refs(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    place = _poi(headers, trip, name="Rom", category="place")
    child = client.post(
        "/v1/pois",
        json={
            "name": "Colosseum",
            "category": "sight",
            "country": "IT",
            "city": "Rom",
            "parent_id": place["id"],
            "trip_ids": [trip["id"]],
        },
        headers=headers,
    ).json()
    item = client.post(
        f"/v1/trips/{trip['id']}/itinerary",
        json={"date": "2026-07-02", "title": "Colosseum", "ref_type": "poi", "ref_id": child["id"]},
        headers=headers,
    ).json()

    assert client.delete(f"/v1/pois/{place['id']}", headers=headers).status_code == 204
    assert client.get(f"/v1/pois/{child['id']}", headers=headers).json()["parent_id"] is None
    assert client.delete(f"/v1/pois/{child['id']}", headers=headers).status_code == 204
    remaining = client.get(f"/v1/trips/{trip['id']}/itinerary", headers=headers).json()
    assert all(entry["id"] != item["id"] for entry in remaining)


def test_itinerary_write_validates_time_format(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    resp = client.post(
        f"/v1/trips/{trip['id']}/itinerary",
        json={"date": "2026-07-02", "time": "9:00", "title": "Invalid"},
        headers=headers,
    )
    assert resp.status_code == 422


def test_itinerary_response_reads_legacy_time_format(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    fake_db.docs["itinerary_item:legacy"] = {
        "_id": "itinerary_item:legacy",
        "type": "itinerary_item",
        "instance_id": "default",
        "trip_id": trip["id"],
        "date": "2026-07-02",
        "time": "9:00",
        "title": "Legacy",
    }
    resp = client.get(f"/v1/trips/{trip['id']}/itinerary", headers=headers)
    assert resp.status_code == 200, resp.text
    assert resp.json()[0]["time"] == "9:00"


def test_note_placeholder_cannot_reference_poi(fake_db, monkeypatch):
    headers, trip = _setup(fake_db, monkeypatch)
    poi = _poi(headers, trip)
    resp = client.post(
        f"/v1/trips/{trip['id']}/itinerary",
        json={
            "date": "2026-07-02",
            "title": "Notiz",
            "kind": "note",
            "ref_type": "poi",
            "ref_id": poi["id"],
        },
        headers=headers,
    )
    assert resp.status_code == 400
