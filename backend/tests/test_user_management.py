import asyncio
import base64

import jwt as pyjwt
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.modules.auth import service as auth_service
from app.modules.trips import service as trips_service

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}


def _setup(fake_db, monkeypatch, tmp_path=None):
    monkeypatch.setattr(settings, "bootstrap_token", "bootstrap-secret")
    if tmp_path:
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
    admin_id = next(
        d["_id"].removeprefix("user:") for d in fake_db.docs.values() if d.get("email") == "admin@example.com"
    )
    return headers, admin_id


def _user_headers(fake_db, uid, role="member"):
    fake_db.docs[f"user:{uid}"] = {
        "_id": f"user:{uid}", "type": "user", "email": f"{uid}@x.com", "name": uid,
        "password_hash": hash_password("password123"), "status": "active",
    }
    fake_db.docs[f"membership:default:{uid}"] = {
        "_id": f"membership:default:{uid}", "type": "membership",
        "instance_id": "default", "user_id": uid, "role": role,
    }
    return {"Authorization": f"Bearer {create_access_token(uid)}", **INSTANCE}, uid


def test_admin_create_list_deactivate_reactivate(fake_db, monkeypatch):
    headers, admin_id = _setup(fake_db, monkeypatch)
    created = client.post(
        "/v1/auth/users",
        json={"email": "neu@example.com", "name": "Neu", "password": "password123", "role": "member"},
        headers=headers,
    )
    assert created.status_code == 201
    uid = created.json()["id"]

    users = client.get("/v1/auth/users", headers=headers).json()
    assert any(u["id"] == uid and u["role"] == "member" for u in users)

    login = client.post("/v1/auth/login", json={"email": "neu@example.com", "password": "password123"})
    assert login.status_code == 200

    client.post(f"/v1/auth/users/{uid}/deactivate", headers=headers)
    assert (
        client.post("/v1/auth/login", json={"email": "neu@example.com", "password": "password123"}).status_code
        == 403
    )
    me = client.get(
        "/v1/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}", **INSTANCE}
    )
    assert me.status_code in (401, 403)

    client.post(f"/v1/auth/users/{uid}/reactivate", headers=headers)
    assert (
        client.post("/v1/auth/login", json={"email": "neu@example.com", "password": "password123"}).status_code
        == 200
    )

    role = client.patch(f"/v1/auth/users/{uid}", json={"role": "trip_creator"}, headers=headers)
    assert role.json()["role"] == "trip_creator"

    forbidden = client.get("/v1/auth/users", headers=_user_headers(fake_db, "max")[0])
    assert forbidden.status_code == 403


def test_trip_owner_invites_guest_needs_admin_approval(fake_db, monkeypatch):
    headers, admin_id = _setup(fake_db, monkeypatch)
    trip = client.post("/v1/trips", json={"title": "Rom"}, headers=headers).json()

    owner_headers, owner_id = _user_headers(fake_db, "owner", role="member")
    asyncio.run(trips_service.add_participant("default", trip["id"], owner_id, "owner", 1.0))

    editor_invite = client.post(
        "/v1/auth/invites",
        json={"email": "e@x.com", "role": "member", "trip_id": trip["id"], "trip_role": "editor"},
        headers=owner_headers,
    )
    assert editor_invite.status_code == 403

    server_invite = client.post(
        "/v1/auth/invites", json={"email": "s@x.com", "role": "member"}, headers=owner_headers
    )
    assert server_invite.status_code == 403

    guest_invite = client.post(
        "/v1/auth/invites",
        json={"email": "g@x.com", "role": "guest", "trip_id": trip["id"], "trip_role": "viewer"},
        headers=owner_headers,
    )
    assert guest_invite.status_code == 201
    assert guest_invite.json()["status"] == "pending_approval"

    _inv, raw = asyncio.run(
        auth_service.create_invite(
            "default", "g@x.com", "guest", owner_id,
            trip_id=trip["id"], trip_role="viewer", require_approval=True,
        )
    )
    blocked = client.post(
        "/v1/auth/invites/accept", json={"token": raw, "name": "G", "password": "password123"}
    )
    assert blocked.status_code == 400

    from app.modules.auth.service import token_hash
    target = next(
        d["_id"] for d in fake_db.docs.values()
        if d.get("type") == "invite" and d.get("token_hash") == token_hash(raw)
    )
    approved = client.post(f"/v1/auth/invites/{target}/approve", headers=headers)
    assert approved.json()["status"] == "pending"
    accepted = client.post(
        "/v1/auth/invites/accept", json={"token": raw, "name": "G", "password": "password123"}
    )
    assert accepted.status_code == 200
    participants = client.get(f"/v1/trips/{trip['id']}/participants", headers=headers).json()
    assert any(p["role"] == "viewer" for p in participants)


def test_password_reset_flow(fake_db, monkeypatch):
    headers, _admin_id = _setup(fake_db, monkeypatch)
    monkeypatch.setattr(auth_service, "new_token", lambda: "reset-token-123")
    resp = client.post("/v1/auth/password-reset/request", json={"email": "admin@example.com"})
    assert resp.status_code == 202
    resets = [d for d in fake_db.docs.values() if d.get("type") == "password_reset"]
    assert len(resets) == 1
    confirm = client.post(
        "/v1/auth/password-reset/confirm", json={"token": "reset-token-123", "password": "newpassword1"}
    )
    assert confirm.status_code == 200
    assert client.post(
        "/v1/auth/login", json={"email": "admin@example.com", "password": "newpassword1"}
    ).status_code == 200
    replay = client.post(
        "/v1/auth/password-reset/confirm", json={"token": "reset-token-123", "password": "other12345"}
    )
    assert replay.status_code == 400


def test_password_reset_request_no_enumeration(fake_db, monkeypatch):
    _setup(fake_db, monkeypatch)
    resp = client.post("/v1/auth/password-reset/request", json={"email": "ghost@example.com"})
    assert resp.status_code == 202
    assert not [d for d in fake_db.docs.values() if d.get("type") == "password_reset"]


def test_profile_and_notifications_and_avatar(fake_db, monkeypatch, tmp_path):
    headers, admin_id = _setup(fake_db, monkeypatch, tmp_path)
    me = client.patch("/v1/auth/me", json={"name": "Admin Neu", "default_currency": "usd"}, headers=headers)
    assert me.json()["name"] == "Admin Neu"
    assert me.json()["default_currency"] == "USD"

    avatar = client.post(
        "/v1/auth/me/avatar",
        files={"file": ("me.png", b"png-bytes", "image/png")},
        headers=headers,
    )
    assert avatar.status_code == 200
    assert avatar.json()["avatar_url"].startswith("/media/")
    bad = client.post(
        "/v1/auth/me/avatar",
        files={"file": ("x.txt", b"no", "text/plain")},
        headers=headers,
    )
    assert bad.status_code == 400

    prefs = client.get("/v1/auth/me/notifications", headers=headers).json()
    assert prefs["email"] is True
    updated = client.put(
        "/v1/auth/me/notifications", json={"email": False, "push": True, "reminders": False, "invites": True},
        headers=headers,
    )
    assert updated.json()["email"] is False
    again = client.get("/v1/auth/me/notifications", headers=headers).json()
    assert again["reminders"] is False


def test_oidc_disabled_and_upsert(fake_db, monkeypatch):
    headers, admin_id = _setup(fake_db, monkeypatch)
    monkeypatch.setattr(settings, "oidc_enabled", False)
    assert client.get("/v1/auth/oidc/login", headers=headers).status_code == 400

    user = asyncio.run(auth_service.upsert_oidc_user("default", "ext@example.com", "Ext User"))
    assert user["email"] == "ext@example.com"
    memberships = [d for d in fake_db.docs.values() if d.get("type") == "membership"]
    assert any(m["user_id"] == user["_id"].removeprefix("user:") and m["role"] == "member" for m in memberships)

    asyncio.run(auth_service.set_user_status(user["_id"].removeprefix("user:"), "suspended"))
    try:
        asyncio.run(auth_service.upsert_oidc_user("default", "ext@example.com", "Ext User"))
        assert False, "should be blocked"
    except Exception as e:
        assert "deactivated" in str(e)


def test_oidc_discovery_flow(fake_db, monkeypatch):
    from app.modules.auth import oidc

    monkeypatch.setattr(settings, "oidc_enabled", True)
    monkeypatch.setattr(settings, "oidc_issuer_url", "https://auth.example.com/application/o/yotei/")
    monkeypatch.setattr(settings, "oidc_client_id", "yotei")
    monkeypatch.setattr(settings, "oidc_client_secret", "secret")
    monkeypatch.setattr(settings, "oidc_redirect_uri", "https://yotei.example.com/v1/auth/oidc/callback")
    discovery = {
        "issuer": "https://auth.example.com/application/o/yotei/",
        "authorization_endpoint": "https://auth.example.com/application/o/yotei/authorize/",
        "token_endpoint": "https://auth.example.com/application/o/yotei/token/",
        "jwks_uri": "https://auth.example.com/application/o/yotei/jwks/",
    }
    monkeypatch.setattr(oidc, "_discovery_cache", discovery)

    url = asyncio.run(oidc.authorize_url())
    assert url.startswith(discovery["authorization_endpoint"])
    assert "client_id=yotei" in url

    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pub = private_key.public_key().public_numbers()

    def _b64int(value: int) -> str:
        raw = value.to_bytes((value.bit_length() + 7) // 8, "big")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    jwk = {"kty": "RSA", "use": "sig", "kid": "test", "alg": "RS256", "n": _b64int(pub.n), "e": _b64int(pub.e)}
    id_token = pyjwt.encode(
        {"iss": discovery["issuer"], "aud": "yotei", "email": "ext@example.com", "name": "Ext"},
        private_key,
        algorithm="RS256",
        headers={"kid": "test"},
    )

    class _Resp:
        def __init__(self, payload, code=200):
            self._payload, self.status_code = payload, code

        def json(self):
            return self._payload

    class _FakeHttp:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def post(self, url, data=None):
            assert url == discovery["token_endpoint"]
            assert data["client_secret"] == "secret"
            return _Resp({"id_token": id_token})

        async def get(self, url):
            assert url == discovery["jwks_uri"]
            return _Resp({"keys": [jwk]})

    monkeypatch.setattr(oidc.httpx, "AsyncClient", _FakeHttp)
    payload = asyncio.run(oidc.exchange_code("some-code"))
    assert payload["email"] == "ext@example.com"
