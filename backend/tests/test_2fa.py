from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.core.totp import generate_secret, otpauth_url, totp_code, verify_totp
from app.main import app

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}

PASSWORD = "supersecret1"


def _make_user(fake_db, email="user@example.com", totp: bool = False) -> str:
    user_id = "u2fa1"
    doc = {
        "_id": f"user:{user_id}",
        "type": "user",
        "email": email,
        "name": "User",
        "password_hash": hash_password(PASSWORD),
        "status": "active",
        "default_currency": "EUR",
    }
    if totp:
        doc["totp_secret"] = generate_secret()
        doc["totp_enabled"] = True
    fake_db.docs[doc["_id"]] = doc
    return user_id


def _headers(user_id: str) -> dict:
    return {"Authorization": f"Bearer {create_access_token(user_id)}", **INSTANCE}


def test_totp_rfc6238_style_vector():
    # RFC 6238 uses an 8-digit SHA1 vector with the ASCII seed "12345678901234567890";
    # our impl is 6-digit — verify self-consistency and window behaviour instead.
    secret = "JBSWY3DPEHPK3PXP"  # base32 of "Hello!\xde\xad\xbe\xef"
    code = totp_code(secret, for_time=59)
    assert len(code) == 6 and code.isdigit()
    assert verify_totp(secret, code, for_time=59)
    assert verify_totp(secret, code, for_time=59 + 30)  # within window +1
    assert not verify_totp(secret, code, for_time=59 + 30 * 5)  # outside window
    assert not verify_totp(secret, "000000", for_time=59) or code == "000000"
    assert not verify_totp(secret, "abc", for_time=59)


def test_otpauth_url_contains_secret_and_issuer():
    url = otpauth_url("JBSWY3DPEHPK3PXP", "a@b.c", issuer="Yotei")
    assert url.startswith("otpauth://totp/Yotei:a%40b.c")
    assert "secret=JBSWY3DPEHPK3PXP" in url


def test_login_without_otp_when_2fa_enabled(fake_db):
    _make_user(fake_db, totp=True)
    resp = client.post("/v1/auth/login", json={"email": "user@example.com", "password": PASSWORD})
    assert resp.status_code == 401
    assert resp.json()["detail"] == "otp_required"


def test_login_with_wrong_otp(fake_db):
    user_id = _make_user(fake_db, totp=True)
    doc = fake_db.docs[f"user:{user_id}"]
    wrong = "000000" if totp_code(doc["totp_secret"]) != "000000" else "111111"
    resp = client.post(
        "/v1/auth/login", json={"email": "user@example.com", "password": PASSWORD, "otp_code": wrong}
    )
    assert resp.status_code == 401
    assert resp.json()["detail"] == "Invalid OTP code"


def test_login_with_correct_otp(fake_db):
    user_id = _make_user(fake_db, totp=True)
    code = totp_code(fake_db.docs[f"user:{user_id}"]["totp_secret"])
    resp = client.post(
        "/v1/auth/login", json={"email": "user@example.com", "password": PASSWORD, "otp_code": code}
    )
    assert resp.status_code == 200
    assert resp.json()["access_token"]


def test_login_without_2fa_still_works(fake_db):
    _make_user(fake_db, totp=False)
    resp = client.post("/v1/auth/login", json={"email": "user@example.com", "password": PASSWORD})
    assert resp.status_code == 200


def test_2fa_setup_enable_disable_flow(fake_db):
    user_id = _make_user(fake_db)
    headers = _headers(user_id)

    status = client.get("/v1/auth/me/2fa", headers=headers).json()
    assert status == {"enabled": False}

    setup = client.post("/v1/auth/me/2fa/setup", headers=headers).json()
    assert setup["secret"] and setup["otpauth_url"].startswith("otpauth://totp/")

    wrong = "000000" if totp_code(setup["secret"]) != "000000" else "111111"
    resp = client.post("/v1/auth/me/2fa/enable", json={"code": wrong}, headers=headers)
    assert resp.status_code == 400

    resp = client.post("/v1/auth/me/2fa/enable", json={"code": totp_code(setup["secret"])}, headers=headers)
    assert resp.status_code == 200 and resp.json() == {"enabled": True}

    me = client.get("/v1/auth/me", headers=headers).json()
    assert me["totp_enabled"] is True

    # login now requires OTP
    resp = client.post("/v1/auth/login", json={"email": "user@example.com", "password": PASSWORD})
    assert resp.status_code == 401

    # disable with correct OTP
    secret = fake_db.docs[f"user:{user_id}"]["totp_secret"]
    resp = client.post("/v1/auth/me/2fa/disable", json={"code": totp_code(secret)}, headers=headers)
    assert resp.status_code == 200 and resp.json() == {"enabled": False}

    # disable again fails (not enabled)
    resp = client.post("/v1/auth/me/2fa/disable", json={"code": "123456"}, headers=headers)
    assert resp.status_code == 400


def test_2fa_disable_with_password(fake_db):
    user_id = _make_user(fake_db, totp=True)
    headers = _headers(user_id)
    resp = client.post("/v1/auth/me/2fa/disable", json={"password": PASSWORD}, headers=headers)
    assert resp.status_code == 200
    assert fake_db.docs[f"user:{user_id}"].get("totp_enabled") is False


def test_admin_login_requires_otp_when_enabled(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "oidc_enabled", False)
    user_id = _make_user(fake_db, email="admin@example.com", totp=True)
    secret = fake_db.docs[f"user:{user_id}"]["totp_secret"]

    resp = client.post("/admin/login", data={"email": "admin@example.com", "password": PASSWORD})
    assert resp.status_code == 200
    assert "Zwei-Faktor-Code erforderlich" in resp.text

    resp = client.post(
        "/admin/login", data={"email": "admin@example.com", "password": PASSWORD, "otp": "999999"}
    )
    if totp_code(secret) == "999999":
        assert resp.status_code in (303, 307)
    else:
        assert "Ungültiger Zwei-Faktor-Code" in resp.text

    resp = client.post(
        "/admin/login",
        data={"email": "admin@example.com", "password": PASSWORD, "otp": totp_code(secret)},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert "yotei_token" in resp.headers.get("set-cookie", "")


def test_admin_login_wrong_password_shows_error(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "oidc_enabled", False)
    _make_user(fake_db, email="admin@example.com")
    resp = client.post("/admin/login", data={"email": "admin@example.com", "password": "wrong-password"})
    assert resp.status_code == 200
    assert "falsch" in resp.text
