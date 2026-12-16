from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core.security import create_access_token, hash_password
from app.main import app
from app.modules.auth import passkeys

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}

PASSWORD = "supersecret1"


def _make_user(fake_db, email="user@example.com", with_passkey=False) -> str:
    user_id = "upk1"
    doc = {
        "_id": f"user:{user_id}",
        "type": "user",
        "email": email,
        "name": "User",
        "password_hash": hash_password(PASSWORD),
        "status": "active",
        "default_currency": "EUR",
    }
    if with_passkey:
        doc["passkeys"] = [
            {
                "id": "Y3JlZA",  # base64url of b"cred"
                "public_key": "cHVia2V5",  # base64url of b"pubkey"
                "sign_count": 0,
                "created_at": "2026-01-01T00:00:00+00:00",
            }
        ]
    fake_db.docs[doc["_id"]] = doc
    return user_id


def _headers(user_id: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id)}", **INSTANCE}


def test_passkey_config_public(fake_db):
    resp = client.get("/v1/auth/passkey/config")
    assert resp.status_code == 200
    body = resp.json()
    assert body["rp_id"] and body["rp_name"]


def test_register_options_and_verify(fake_db, monkeypatch):
    user_id = _make_user(fake_db)
    headers = _headers(user_id)
    opts = client.post("/v1/auth/passkey/setup/options", headers=headers).json()
    assert opts["challenge"] and opts["rp"]["id"] and opts["challenge_id"]
    assert fake_db.docs[f"webauthn_challenge:{opts['challenge_id']}"]["purpose"] == "register"

    monkeypatch.setattr(
        passkeys,
        "verify_registration_response",
        lambda **kw: SimpleNamespace(credential_id=b"cred", credential_public_key=b"pubkey", sign_count=0),
    )
    resp = client.post(
        "/v1/auth/passkey/setup",
        json={"challenge_id": opts["challenge_id"], "credential": {"id": "Y3JlZA", "response": {}}},
        headers=headers,
    )
    assert resp.status_code == 201
    doc = fake_db.docs[f"user:{user_id}"]
    assert doc["passkeys"][0]["id"] == "Y3JlZA"

    listed = client.get("/v1/auth/me/passkeys", headers=headers).json()
    assert listed[0]["id"] == "Y3JlZA"

    resp = client.delete("/v1/auth/me/passkeys/Y3JlZA", headers=headers)
    assert resp.status_code == 200
    assert fake_db.docs[f"user:{user_id}"].get("passkeys") == []

    resp = client.delete("/v1/auth/me/passkeys/Y3JlZA", headers=headers)
    assert resp.status_code == 404


def test_register_rejects_invalid_attestation(fake_db, monkeypatch):
    user_id = _make_user(fake_db)
    headers = _headers(user_id)
    opts = client.post("/v1/auth/passkey/setup/options", headers=headers).json()

    def boom(**kw):
        raise ValueError("bad attestation")

    monkeypatch.setattr(passkeys, "verify_registration_response", boom)
    resp = client.post(
        "/v1/auth/passkey/setup",
        json={"challenge_id": opts["challenge_id"], "credential": {"id": "x", "response": {}}},
        headers=headers,
    )
    assert resp.status_code == 400


def test_passkey_login_flow(fake_db, monkeypatch):
    user_id = _make_user(fake_db, with_passkey=True)

    resp = client.post("/v1/auth/passkey/login/options", json={"email": "nobody@example.com"})
    assert resp.status_code == 404

    opts = client.post("/v1/auth/passkey/login/options", json={"email": "user@example.com"}).json()
    assert opts["challenge"] and opts["challenge_id"] and opts["allowCredentials"]

    monkeypatch.setattr(
        passkeys,
        "verify_authentication_response",
        lambda **kw: SimpleNamespace(new_sign_count=1),
    )
    resp = client.post(
        "/v1/auth/passkey/login",
        json={"email": "user@example.com", "challenge_id": opts["challenge_id"], "credential": {"id": "Y3JlZA"}},
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"]
    assert fake_db.docs[f"user:{user_id}"]["passkeys"][0]["sign_count"] == 1


def test_passkey_login_unknown_credential(fake_db, monkeypatch):
    _make_user(fake_db, with_passkey=True)
    opts = client.post("/v1/auth/passkey/login/options", json={"email": "user@example.com"}).json()
    resp = client.post(
        "/v1/auth/passkey/login",
        json={"email": "user@example.com", "challenge_id": opts["challenge_id"], "credential": {"id": "b3RoZXI"}},
    )
    assert resp.status_code == 400
