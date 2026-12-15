import asyncio

from fastapi.testclient import TestClient

from app.core import plugins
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
    return {"Authorization": f"Bearer {token}", **INSTANCE}


def test_plugin_registered_with_hook(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    assert "languagepacks" in plugins.PLUGINS
    listed = client.get("/v1/plugins", headers=headers).json()
    lp = next(p for p in listed if p["name"] == "languagepacks")
    assert "i18n_pack" in lp["hooks"]


def test_locales_and_packs(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    locales = client.get("/v1/i18n/locales", headers=headers).json()
    assert locales["base"] == "en"
    assert set(locales["locales"]) >= {"en", "de"}

    de = client.get("/v1/i18n/de", headers=headers).json()
    assert de["strings"]["nav.home"] == "Start"
    assert de["strings"]["home.open_debts"] == "Offene Schulden"

    en = client.get("/v1/i18n/en", headers=headers).json()
    assert en["strings"]["nav.home"] == "Home"

    unknown = client.get("/v1/i18n/fr", headers=headers)
    assert unknown.status_code == 404


def test_instance_overrides_merge(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    client.put(
        "/v1/i18n/de/overrides",
        json={"overrides": {"nav.home": "Dashboard", "custom.key": "nur hier"}},
        headers=headers,
    )
    pack = client.get("/v1/i18n/de", headers=headers).json()["strings"]
    assert pack["nav.home"] == "Dashboard"
    assert pack["custom.key"] == "nur hier"
    assert pack["nav.trip"] == "Reise"

    en = client.get("/v1/i18n/en", headers=headers).json()["strings"]
    assert "custom.key" not in en

    over = client.get("/v1/i18n/de/overrides", headers=headers).json()
    assert over["overrides"]["nav.home"] == "Dashboard"


def test_overrides_admin_only(fake_db, monkeypatch):
    _setup(fake_db, monkeypatch)
    from app.core.security import create_access_token, hash_password

    fake_db.docs["user:max"] = {
        "_id": "user:max", "type": "user", "email": "max@x.com", "name": "Max",
        "password_hash": hash_password("password123"), "status": "active",
    }
    fake_db.docs["membership:default:max"] = {
        "_id": "membership:default:max", "type": "membership",
        "instance_id": "default", "user_id": "max", "role": "member",
    }
    member_headers = {"Authorization": f"Bearer {create_access_token('max')}", **INSTANCE}
    resp = client.put("/v1/i18n/de/overrides", json={"overrides": {}}, headers=member_headers)
    assert resp.status_code == 403


def test_hook_and_disabled(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    pack = asyncio.run(plugins.call_hook("i18n_pack", "de", instance_id="default"))
    assert pack["nav.home"] == "Start"

    client.post("/v1/plugins/languagepacks/disable", headers=headers)
    assert asyncio.run(plugins.call_hook("i18n_pack", "de", instance_id="default")) is None
    assert client.get("/v1/i18n/de", headers=headers).status_code == 404


def test_custom_pack_upload_list_get_delete(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    assert client.get("/v1/i18n/fr", headers=headers).status_code == 404

    resp = client.post(
        "/v1/i18n/packs",
        json={"locale": "fr", "name": "Français", "strings": {"nav.home": "Accueil"}},
        headers=headers,
    )
    assert resp.status_code == 201
    assert resp.json()["locale"] == "fr"

    locales = client.get("/v1/i18n/locales", headers=headers).json()
    assert "fr" in locales["locales"]
    assert locales["custom"] == ["fr"]

    fr = client.get("/v1/i18n/fr", headers=headers).json()
    assert fr["strings"]["nav.home"] == "Accueil"
    assert fr["strings"]["nav.trip"] == "Trip"

    client.put(
        "/v1/i18n/fr/overrides", json={"overrides": {"nav.home": "Tableau"}}, headers=headers
    )
    fr = client.get("/v1/i18n/fr", headers=headers).json()
    assert fr["strings"]["nav.home"] == "Tableau"

    assert client.delete("/v1/i18n/packs/fr", headers=headers).status_code == 200
    assert client.get("/v1/i18n/fr", headers=headers).status_code == 404
    assert client.delete("/v1/i18n/packs/fr", headers=headers).status_code == 404


def test_custom_pack_validation_and_admin_only(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    assert client.post(
        "/v1/i18n/packs", json={"locale": "not a locale!", "strings": {}}, headers=headers
    ).status_code == 400
    assert client.post(
        "/v1/i18n/packs", json={"locale": "fr", "strings": {"a": 1}}, headers=headers
    ).status_code == 400

    from app.core.security import create_access_token, hash_password

    fake_db.docs["user:max"] = {
        "_id": "user:max", "type": "user", "email": "max@x.com", "name": "Max",
        "password_hash": hash_password("password123"), "status": "active",
    }
    fake_db.docs["membership:default:max"] = {
        "_id": "membership:default:max", "type": "membership",
        "instance_id": "default", "user_id": "max", "role": "member",
    }
    member_headers = {"Authorization": f"Bearer {create_access_token('max')}", **INSTANCE}
    assert client.post(
        "/v1/i18n/packs", json={"locale": "fr", "strings": {}}, headers=member_headers
    ).status_code == 403
    assert client.delete("/v1/i18n/packs/fr", headers=member_headers).status_code == 403
