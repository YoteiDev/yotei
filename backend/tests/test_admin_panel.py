import json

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
    return {"Authorization": f"Bearer {token}", **INSTANCE}


def test_status_page_public(fake_db, monkeypatch, tmp_path):
    _setup(fake_db, monkeypatch, tmp_path)
    html = client.get("/status")
    assert html.status_code == 200
    assert "Systemstatus" in html.text
    js = client.get("/v1/status")
    assert js.status_code == 200
    data = js.json()
    assert data["components"]["api"] == "ok"
    assert any(p["name"] == "fx" for p in data["plugins"])


def test_login_page_and_oidc_button(fake_db, monkeypatch, tmp_path):
    _setup(fake_db, monkeypatch, tmp_path)
    page = client.get("/admin/login")
    assert page.status_code == 200
    assert "SSO" not in page.text
    monkeypatch.setattr(settings, "oidc_enabled", True)
    page = client.get("/admin/login")
    assert "SSO" in page.text
    resp = client.get("/admin/login/oidc", follow_redirects=False)
    assert resp.status_code in (303, 307)
    assert "/v1/auth/oidc/login" in resp.headers["location"]


def test_admin_pages_require_admin(fake_db, monkeypatch, tmp_path):
    _setup(fake_db, monkeypatch, tmp_path)
    for path in ["/admin/", "/admin/users", "/admin/settings", "/admin/plugins", "/admin/locales", "/admin/labels"]:
        assert client.get(path).status_code == 401, path


def test_admin_pages_render(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    client.post("/v1/trips", json={"title": "Rom", "labels": ["sommer"]}, headers=headers)
    for path in ["/admin/", "/admin/users", "/admin/settings", "/admin/plugins", "/admin/locales", "/admin/labels"]:
        resp = client.get(path, headers=headers)
        assert resp.status_code == 200, (path, resp.text[:200])
    assert "fx" in client.get("/admin/plugins", headers=headers).text
    assert "sommer" in client.get("/admin/labels", headers=headers).text
    assert "Rom" in client.get("/admin/", headers=headers).text


def test_user_management_via_panel(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    resp = client.post(
        "/admin/users",
        data={"email": "neu@x.com", "name": "Neu", "password": "password123", "role": "member"},
        headers=headers,
        follow_redirects=False,
    )
    assert resp.status_code == 303
    users = client.get("/v1/auth/users", headers=headers).json()
    uid = next(u["id"] for u in users if u["email"] == "neu@x.com")

    client.post(f"/admin/users/{uid}/deactivate", headers=headers)
    assert client.post("/v1/auth/login", json={"email": "neu@x.com", "password": "password123"}).status_code == 403
    client.post(f"/admin/users/{uid}/reactivate", headers=headers)
    assert client.post("/v1/auth/login", json={"email": "neu@x.com", "password": "password123"}).status_code == 200

    client.post(f"/admin/users/{uid}/role", data={"role": "trip_creator"}, headers=headers)
    users = client.get("/v1/auth/users", headers=headers).json()
    assert next(u for u in users if u["id"] == uid)["role"] == "trip_creator"

    invite = client.post(
        "/admin/users/invite", data={"email": "inv@x.com", "role": "guest"}, headers=headers
    )
    assert invite.status_code == 200
    assert "inv@x.com" in invite.text


def test_settings_plugins_locales_via_panel(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    client.post(
        "/admin/settings", data={"settings_json": json.dumps({"theme": "dark"})}, headers=headers
    )
    assert client.get("/v1/admin/settings", headers=headers).json()["settings"]["theme"] == "dark"

    client.post("/admin/plugins/fx/toggle", data={"enable": "false"}, headers=headers)
    listed = client.get("/v1/plugins", headers=headers).json()
    assert next(p for p in listed if p["name"] == "fx")["enabled"] is False
    client.post(
        "/admin/plugins/fx/settings",
        data={"settings_json": json.dumps({"provider": "manual", "rates": {"USD": 0.9}})},
        headers=headers,
    )
    listed = client.get("/v1/plugins", headers=headers).json()
    assert next(p for p in listed if p["name"] == "fx")["settings"]["rates"]["USD"] == 0.9

    client.post(
        "/admin/locales/de/overrides",
        data={"overrides_json": json.dumps({"nav.home": "Dashboard"})},
        headers=headers,
    )
    pack = client.get("/v1/i18n/de", headers=headers).json()
    assert pack["strings"]["nav.home"] == "Dashboard"


def test_locale_pack_upload_via_panel(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    page = client.get("/admin/locales", headers=headers)
    assert page.status_code == 200
    resp = client.post(
        "/admin/locales/packs",
        data={"locale": "fr", "name": "Français", "pack_json": json.dumps({"strings": {"nav.home": "Accueil"}})},
        headers=headers,
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "fr" in client.get("/v1/i18n/locales", headers=headers).json()["custom"]
    assert client.get("/v1/i18n/fr", headers=headers).json()["strings"]["nav.home"] == "Accueil"
    client.post("/admin/locales/packs/fr/delete", headers=headers)
    assert "fr" not in client.get("/v1/i18n/locales", headers=headers).json()["custom"]


def test_export_and_backup_via_panel(fake_db, monkeypatch, tmp_path):
    headers = _setup(fake_db, monkeypatch, tmp_path)
    client.post("/v1/trips", json={"title": "Rom"}, headers=headers)
    export = client.get("/admin/export", headers=headers)
    assert export.status_code == 200
    assert json.loads(export.content)["kind"] == "instance_export"
    client.post("/admin/backups", headers=headers)
    backups = client.get("/v1/admin/backups", headers=headers).json()
    assert len(backups) == 1
