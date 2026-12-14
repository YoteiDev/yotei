import asyncio

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, decode_access_token, hash_password, verify_password
from app.main import app
from app.modules.auth import service

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}


def test_password_hash_and_verify():
    h = hash_password("secret123")
    assert verify_password("secret123", h)
    assert not verify_password("wrong", h)


def test_no_public_registration_route():
    paths = client.get("/openapi.json").json()["paths"]
    for path in paths:
        assert "register" not in path.lower(), f"unexpected open registration route: {path}"


def test_token_roundtrip():
    token = create_access_token("abc123")
    assert decode_access_token(token)["sub"] == "abc123"


def test_bootstrap_creates_first_admin(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "bootstrap_token", "bootstrap-secret")
    resp = client.post(
        "/v1/auth/bootstrap",
        json={
            "bootstrap_token": "bootstrap-secret",
            "instance_id": "default",
            "email": "admin@example.com",
            "name": "Admin",
            "password": "supersecret1",
        },
    )
    assert resp.status_code == 201
    assert resp.json()["roles"] == {"default": "admin"}


def test_bootstrap_rejected_with_wrong_token(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "bootstrap_token", "bootstrap-secret")
    resp = client.post(
        "/v1/auth/bootstrap",
        json={
            "bootstrap_token": "wrong",
            "instance_id": "default",
            "email": "admin@example.com",
            "name": "Admin",
            "password": "supersecret1",
        },
    )
    assert resp.status_code == 403


def _bootstrap_and_login(fake_db, monkeypatch):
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
    resp = client.post("/v1/auth/login", json={"email": "admin@example.com", "password": "supersecret1"})
    assert resp.status_code == 200
    return resp.json()["access_token"]


def test_login_wrong_password(fake_db, monkeypatch):
    _bootstrap_and_login(fake_db, monkeypatch)
    resp = client.post("/v1/auth/login", json={"email": "admin@example.com", "password": "nope"})
    assert resp.status_code == 401


def test_unauthenticated_rejected(fake_db):
    resp = client.get("/v1/auth/me")
    assert resp.status_code == 401


def test_me_endpoint(fake_db, monkeypatch):
    token = _bootstrap_and_login(fake_db, monkeypatch)
    resp = client.get("/v1/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200
    assert resp.json()["email"] == "admin@example.com"
    assert resp.json()["roles"] == {"default": "admin"}


def test_invite_flow_create_accept_login(fake_db, monkeypatch):
    admin_token = _bootstrap_and_login(fake_db, monkeypatch)
    auth = {"Authorization": f"Bearer {admin_token}", **INSTANCE}

    resp = client.post("/v1/auth/invites", json={"email": "friend@example.com", "role": "member"}, headers=auth)
    assert resp.status_code == 201
    assert resp.json()["status"] == "pending"

    _invite, raw_token = asyncio.run(
        service.create_invite("default", "friend@example.com", "member", created_by="admin")
    )
    accept_resp = client.post(
        "/v1/auth/invites/accept",
        json={"token": raw_token, "name": "Friend", "password": "password123"},
    )
    assert accept_resp.status_code == 200

    login_resp = client.post("/v1/auth/login", json={"email": "friend@example.com", "password": "password123"})
    assert login_resp.status_code == 200

    replay = client.post(
        "/v1/auth/invites/accept",
        json={"token": raw_token, "name": "Friend", "password": "password123"},
    )
    assert replay.status_code == 400


def test_invite_requires_admin_role(fake_db, monkeypatch):
    _bootstrap_and_login(fake_db, monkeypatch)
    _invite, raw_token = asyncio.run(
        service.create_invite("default", "member@example.com", "member", created_by="admin")
    )
    asyncio.run(service.accept_invite(raw_token, "Member", "password123"))
    member_login = client.post(
        "/v1/auth/login", json={"email": "member@example.com", "password": "password123"}
    )
    member_token = member_login.json()["access_token"]
    resp = client.post(
        "/v1/auth/invites",
        json={"email": "other@example.com"},
        headers={"Authorization": f"Bearer {member_token}", **INSTANCE},
    )
    assert resp.status_code == 403


def test_list_and_revoke_invites_as_admin(fake_db, monkeypatch):
    admin_token = _bootstrap_and_login(fake_db, monkeypatch)
    auth = {"Authorization": f"Bearer {admin_token}", **INSTANCE}
    invite, _raw = asyncio.run(service.create_invite("default", "x@example.com", "viewer", created_by="admin"))

    list_resp = client.get("/v1/auth/invites", headers=auth)
    assert list_resp.status_code == 200
    assert any(i["email"] == "x@example.com" for i in list_resp.json())

    revoke_resp = client.post(f"/v1/auth/invites/{invite['_id']}/revoke", headers=auth)
    assert revoke_resp.status_code == 200
    assert revoke_resp.json()["status"] == "revoked"
