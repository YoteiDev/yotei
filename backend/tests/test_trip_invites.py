from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.main import app

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}


def _user(fake_db, uid, email, name="User"):
    fake_db.docs[f"user:{uid}"] = {
        "_id": f"user:{uid}",
        "type": "user",
        "email": email,
        "name": name,
        "password_hash": hash_password("supersecret1"),
        "status": "active",
        "default_currency": "EUR",
    }


def _headers(uid):
    return {"Authorization": f"Bearer {create_access_token(uid)}", **INSTANCE}


def _setup(fake_db):
    _user(fake_db, "owner1", "owner@example.com", "Owner")
    _user(fake_db, "friend1", "friend@example.com", "Friend")
    fake_db.docs["membership:default:owner1"] = {
        "_id": "membership:default:owner1", "type": "membership",
        "instance_id": "default", "user_id": "owner1", "role": "trip_creator",
    }
    trip = client.post(
        "/v1/trips", json={"title": "Japan"}, headers=_headers("owner1")
    ).json()
    return trip


def test_create_trip_invite_owner_only(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    trip = _setup(fake_db)
    # friend is not a participant/editor -> 403
    resp = client.post(
        f"/v1/trips/{trip['id']}/invites",
        json={"email": "friend@example.com", "role": "editor"},
        headers=_headers("friend1"),
    )
    assert resp.status_code == 403

    resp = client.post(
        f"/v1/trips/{trip['id']}/invites",
        json={"email": "friend@example.com", "role": "editor"},
        headers=_headers("owner1"),
    )
    assert resp.status_code == 201
    body = resp.json()
    assert body["link"].endswith(body["link"].split("/invite/")[1])
    assert "/invite/" in body["link"]
    assert body["trip_role"] == "editor"

    listed = client.get(f"/v1/trips/{trip['id']}/invites", headers=_headers("owner1")).json()
    assert len(listed) == 1 and listed[0]["email"] == "friend@example.com"


def test_add_participant_creates_notification(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    trip = _setup(fake_db)
    resp = client.post(
        f"/v1/trips/{trip['id']}/participants",
        json={"user_id": "friend1", "role": "viewer"},
        headers=_headers("owner1"),
    )
    assert resp.status_code == 201

    inbox = client.get("/v1/auth/me/inbox", headers=_headers("friend1")).json()
    assert len(inbox) == 1
    assert inbox[0]["ntype"] == "trip_invite"
    assert inbox[0]["data"]["trip_id"] == trip["id"]
    assert inbox[0]["read"] is False

    nid = inbox[0]["id"]
    assert client.post(f"/v1/auth/me/inbox/{nid}/read", headers=_headers("friend1")).status_code == 200
    inbox = client.get("/v1/auth/me/inbox", headers=_headers("friend1")).json()
    assert inbox[0]["read"] is True
    # other user cannot read it
    assert client.post(f"/v1/auth/me/inbox/{nid}/read", headers=_headers("owner1")).status_code == 404


def test_user_search(fake_db):
    _setup(fake_db)
    resp = client.get("/v1/auth/users/search", params={"q": "friend"}, headers=_headers("owner1"))
    assert resp.status_code == 200
    results = resp.json()
    assert any(r["email"] == "friend@example.com" for r in results)
    assert client.get("/v1/auth/users/search", params={"q": "x"}, headers=_headers("owner1")).json() == []


def test_trip_image_upload(fake_db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "storage"))
    trip = _setup(fake_db)
    resp = client.post(
        f"/v1/trips/{trip['id']}/image",
        files={"file": ("icon.png", b"\x89PNG", "image/png")},
        headers=_headers("owner1"),
    )
    assert resp.status_code == 200
    assert resp.json()["image_url"]
    trip_doc = fake_db.docs[trip["id"]]
    assert trip_doc["image_url"] == resp.json()["image_url"]


def test_public_invite_page_and_accept(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    trip = _setup(fake_db)
    created = client.post(
        f"/v1/trips/{trip['id']}/invites",
        json={"email": "neu@example.com", "role": "editor"},
        headers=_headers("owner1"),
    ).json()
    token = created["link"].split("/invite/")[1]

    page = client.get(f"/invite/{token}")
    assert page.status_code == 200
    assert "neu@example.com" in page.text and "Japan" in page.text

    bad = client.get("/invite/ungueltig")
    assert bad.status_code == 200 and "ungültig" in bad.text

    resp = client.post(
        f"/invite/{token}",
        data={"name": "Neu", "password": "supersecret1", "default_currency": "EUR"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    login = client.post("/v1/auth/login", json={"email": "neu@example.com", "password": "supersecret1"})
    assert login.status_code == 200
    # second accept fails
    resp = client.post(f"/invite/{token}", data={"name": "Neu2", "password": "supersecret1"})
    assert resp.status_code == 200 and "ungültig" in resp.text or "bereits" in resp.text


def test_status_includes_setup_progress(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    resp = client.get("/v1/status")
    assert resp.status_code == 200
    prog = resp.json()["setup_progress"]
    assert prog["total"] == 6 and 0 <= prog["percent"] <= 100
    assert any(s["key"] == "trip" and s["done"] is False for s in prog["steps"])


def test_status_includes_version_compat(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    monkeypatch.setattr(settings, "min_app_version", "0.2.0")
    resp = client.get("/v1/status")
    assert resp.status_code == 200
    body = resp.json()
    assert body["version"] and body["version"] != "0.1.0-alpha"
    assert body["min_app_version"] == "0.2.0"
def test_delete_trip_only_in_planning(fake_db):
    trip = _setup(fake_db)
    h = _headers("owner1")
    assert client.delete(f"/v1/trips/{trip['id']}", headers=h).status_code == 204
    trip2 = client.post("/v1/trips", json={"title": "T2"}, headers=h).json()
    client.post(f"/v1/trips/{trip2['id']}/phase", json={"phase": "pre_trip"}, headers=h)
    r = client.delete(f"/v1/trips/{trip2['id']}", headers=h)
    assert r.status_code == 409


def test_revoke_trip_invite(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "smtp_host", "")
    trip = _setup(fake_db)
    h = _headers("owner1")
    created = client.post(
        f"/v1/trips/{trip['id']}/invites", json={"email": "x@y.z", "role": "viewer"}, headers=h
    ).json()
    r = client.delete(f"/v1/trips/{trip['id']}/invites/{created['id']}", headers=h)
    assert r.status_code == 204
    listed = client.get(f"/v1/trips/{trip['id']}/invites", headers=h).json()
    assert listed[0]["status"] == "revoked"
    # friend (not owner) cannot revoke
    client.post(f"/v1/trips/{trip['id']}/participants", json={"user_id": "friend1", "role": "editor"}, headers=h)
    created2 = client.post(
        f"/v1/trips/{trip['id']}/invites", json={"email": "x2@y.z", "role": "viewer"}, headers=h
    ).json()
    r = client.delete(f"/v1/trips/{trip['id']}/invites/{created2['id']}", headers=_headers("friend1"))
    assert r.status_code == 403


def test_delete_poi(fake_db):
    _setup(fake_db)
    h = _headers("owner1")
    poi = client.post("/v1/pois", json={"name": "Temp", "country": "DE", "city": "Berlin"}, headers=h).json()
    assert client.delete(f"/v1/pois/{poi['id']}", headers=h).status_code == 204
    assert client.get(f"/v1/pois/{poi['id']}", headers=h).status_code == 404
