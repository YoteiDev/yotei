import json

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, hash_password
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


def _member_headers(fake_db, uid="max"):
    fake_db.docs[f"user:{uid}"] = {
        "_id": f"user:{uid}", "type": "user", "email": f"{uid}@x.com", "name": uid,
        "password_hash": hash_password("password123"), "status": "active",
    }
    fake_db.docs[f"membership:default:{uid}"] = {
        "_id": f"membership:default:{uid}", "type": "membership",
        "instance_id": "default", "user_id": uid, "role": "member",
    }
    return {"Authorization": f"Bearer {create_access_token(uid)}", **INSTANCE}


def test_settings_get_put(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    assert client.get("/v1/admin/settings", headers=headers).json()["settings"] == {}
    updated = client.put("/v1/admin/settings", json={"settings": {"theme": "dark"}}, headers=headers)
    assert updated.json()["settings"]["theme"] == "dark"
    again = client.get("/v1/admin/settings", headers=headers).json()
    assert again["settings"] == {"theme": "dark"}
    assert client.get("/v1/admin/settings", headers=_member_headers(fake_db)).status_code == 403


def test_audit_endpoint(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    client.post("/v1/trips", json={"title": "Rom"}, headers=headers)
    audit = client.get("/v1/admin/audit", headers=headers).json()
    assert audit["total"] >= 1
    assert any(i["action"] == "trip.created" for i in audit["items"])


def test_export_excludes_secrets(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    client.post("/v1/trips", json={"title": "Rom"}, headers=headers)
    resp = client.get("/v1/admin/export", headers=headers)
    assert resp.status_code == 200
    payload = json.loads(resp.content)
    assert payload["kind"] == "instance_export"
    assert payload["doc_count"] == len(payload["docs"])
    users = [d for d in payload["docs"] if d.get("type") == "user"]
    assert users and all("password_hash" not in d for d in users)
    assert not any(d.get("type") == "password_reset" for d in payload["docs"])


def test_backup_create_list_restore(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    trip = client.post("/v1/trips", json={"title": "Rom"}, headers=headers).json()

    backup = client.post("/v1/admin/backups", headers=headers).json()
    assert backup["doc_count"] >= 1
    backups = client.get("/v1/admin/backups", headers=headers).json()
    assert len(backups) == 1

    client.delete(f"/v1/trips/{trip['id']}", headers=headers)
    assert client.get("/v1/trips", headers=headers).json() == []

    restored = client.post(
        f"/v1/admin/backups/{backup['_id'].split(':', 1)[1]}/restore", params={"mode": "replace"}, headers=headers
    )
    assert restored.status_code == 200
    assert restored.json()["imported"] >= 1
    trips = client.get("/v1/trips", headers=headers).json()
    assert any(t["title"] == "Rom" for t in trips)


def test_import_merge_skips_existing(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    client.post("/v1/trips", json={"title": "Alt"}, headers=headers)
    export = json.loads(client.get("/v1/admin/export", headers=headers).content)
    export["docs"].append({
        "_id": "trip:newone", "type": "trip", "instance_id": "default",
        "title": "Importiert", "phase": "planning",
    })
    resp = client.post(
        "/v1/admin/import",
        params={"mode": "merge"},
        files={"file": ("export.json", json.dumps(export).encode(), "application/json")},
        headers=headers,
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["skipped"] >= 1
    titles = [t["title"] for t in client.get("/v1/trips", headers=headers).json()]
    assert "Alt" in titles and "Importiert" in titles


def test_import_rejects_garbage(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    resp = client.post(
        "/v1/admin/import",
        files={"file": ("x.json", b"not json", "application/json")},
        headers=headers,
    )
    assert resp.status_code == 400
    resp2 = client.post(
        "/v1/admin/import",
        files={"file": ("x.json", b'{"kind":"other"}', "application/json")},
        headers=headers,
    )
    assert resp2.status_code == 400
