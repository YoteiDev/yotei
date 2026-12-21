from fastapi.testclient import TestClient

from app.main import app


def test_health():
    client = TestClient(app)
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json() == {"status": "ok"}


def test_root_redirects_to_admin_login():
    client = TestClient(app)
    resp = client.get("/", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/login"


def test_assetlinks_json(fake_db, monkeypatch):
    from app.core.config import settings

    monkeypatch.setattr(settings, "android_package_name", "app.yotei")
    monkeypatch.setattr(settings, "android_sha256_fingerprints", "aa:bb, cc:dd")
    client = TestClient(app)
    resp = client.get("/.well-known/assetlinks.json")
    assert resp.status_code == 200
    stmt = resp.json()["asset_statements"][0]
    assert stmt["target"]["package_name"] == "app.yotei"
    assert stmt["target"]["sha256_cert_fingerprints"] == ["AA:BB", "CC:DD"]


def test_oidc_login_html_redirect_for_browsers(fake_db, monkeypatch):
    from app.modules.auth import oidc as oidc_module

    async def fake_authorize_url():
        return "https://idp.example.com/authorize?client_id=yotei"

    monkeypatch.setattr(oidc_module, "authorize_url", fake_authorize_url)
    client = TestClient(app)
    resp = client.get("/v1/auth/oidc/login", headers={"accept": "text/html"})
    assert resp.status_code == 200
    assert "text/html" in resp.headers["content-type"]
    assert "window.location.replace" in resp.text
    assert "idp.example.com" in resp.text
    api = client.get("/v1/auth/oidc/login", headers={"accept": "*/*"}, follow_redirects=False)
    assert api.status_code in (302, 307)
    assert api.headers["location"].startswith("https://idp.example.com/")
