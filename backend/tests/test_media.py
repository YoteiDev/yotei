import pytest
from fastapi.testclient import TestClient

from app.core import storage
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
    trip = client.post("/v1/trips", json={"title": "Rom"}, headers=headers).json()
    return headers, trip


def test_local_storage_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "s"))
    s = storage.LocalStorage(settings.storage_dir)
    import asyncio

    asyncio.run(s.put("inst/trip/pic.jpg", b"img-bytes", "image/jpeg"))
    assert asyncio.run(s.get("inst/trip/pic.jpg")) == b"img-bytes"
    assert s.url("inst/trip/pic.jpg") == "/media/inst/trip/pic.jpg"
    asyncio.run(s.delete("inst/trip/pic.jpg"))
    with pytest.raises(Exception):
        asyncio.run(s.get("inst/trip/pic.jpg"))


def test_local_storage_rejects_path_traversal(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path / "s"))
    s = storage.LocalStorage(settings.storage_dir)
    import asyncio

    with pytest.raises(Exception):
        asyncio.run(s.put("../evil.jpg", b"x", "image/jpeg"))


def test_storage_factory_selects_local(fake_db, monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "storage_backend", "local")
    monkeypatch.setattr(settings, "storage_dir", str(tmp_path))
    assert isinstance(storage.get_storage(), storage.LocalStorage)


def test_media_upload_list_delete(fake_db, monkeypatch, tmp_path):
    headers, trip = _setup(fake_db, monkeypatch, tmp_path)
    resp = client.post(
        f"/v1/trips/{trip['id']}/media",
        params={"kind": "photo"},
        files={"file": ("strand.jpg", b"jpeg-bytes", "image/jpeg")},
        headers=headers,
    )
    assert resp.status_code == 201, resp.text
    media = resp.json()
    assert media["kind"] == "photo"
    assert media["url"].startswith("/media/")
    assert (tmp_path / "storage" / media["storage_key"]).exists()

    listed = client.get(f"/v1/trips/{trip['id']}/media", headers=headers).json()
    assert len(listed) == 1

    resp = client.post(
        f"/v1/trips/{trip['id']}/media",
        params={"kind": "photo"},
        files={"file": ("x.exe", b"MZ", "application/octet-stream")},
        headers=headers,
    )
    assert resp.status_code == 400

    dele = client.delete(f"/v1/media/{media['id']}", headers=headers)
    assert dele.status_code == 204
    assert not (tmp_path / "storage" / media["storage_key"]).exists()
