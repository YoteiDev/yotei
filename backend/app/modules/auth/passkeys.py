import json
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from webauthn import (
    generate_authentication_options,
    generate_registration_options,
    verify_authentication_response,
    verify_registration_response,
)
from webauthn.helpers import base64url_to_bytes, bytes_to_base64url, options_to_json
from webauthn.helpers.structs import (
    AuthenticatorSelectionCriteria,
    PublicKeyCredentialDescriptor,
    PublicKeyCredentialType,
    UserVerificationRequirement,
)

from ...core import couch
from ...core.config import settings

CHALLENGE_TTL_MINUTES = 5


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def rp_origins() -> list[str]:
    origins = [o.strip() for o in settings.webauthn_origins.split(",") if o.strip()]
    if not origins and settings.public_base_url:
        origins = [settings.public_base_url.rstrip("/")]
    return origins


async def _store_challenge(purpose: str, challenge: bytes, user_id: str | None = None, email: str | None = None) -> str:
    challenge_id = secrets.token_hex(16)
    doc = {
        "_id": f"webauthn_challenge:{challenge_id}",
        "type": "webauthn_challenge",
        "purpose": purpose,
        "challenge": bytes_to_base64url(challenge),
        "user_id": user_id,
        "email": email,
        "created_at": utcnow(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(minutes=CHALLENGE_TTL_MINUTES)).isoformat(),
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return challenge_id


async def _pop_challenge(challenge_id: str, purpose: str) -> dict:
    try:
        doc = await couch.db.get_doc(settings.couchdb_db, f"webauthn_challenge:{challenge_id}")
    except LookupError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown or expired challenge")
    if doc.get("purpose") != purpose:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Challenge purpose mismatch")
    if datetime.fromisoformat(doc["expires_at"]) < datetime.now(timezone.utc):
        await couch.db.delete_doc(settings.couchdb_db, doc["_id"])
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Challenge expired")
    await couch.db.delete_doc(settings.couchdb_db, doc["_id"])
    return doc


def _cred_descriptor(cred: dict) -> PublicKeyCredentialDescriptor:
    return PublicKeyCredentialDescriptor(type=PublicKeyCredentialType.PUBLIC_KEY, id=base64url_to_bytes(cred["id"]))


async def _user_doc(user_id: str) -> dict:
    return await couch.db.get_doc(settings.couchdb_db, f"user:{user_id}")


async def registration_options(user_id: str, email: str) -> dict:
    doc = await _user_doc(user_id)
    existing = doc.get("passkeys", [])
    challenge = secrets.token_bytes(32)
    options = generate_registration_options(
        rp_id=settings.webauthn_rp_id,
        rp_name=settings.webauthn_rp_name,
        user_name=email,
        user_id=user_id.encode(),
        user_display_name=doc.get("name") or email,
        challenge=challenge,
        exclude_credentials=[_cred_descriptor(c) for c in existing] if existing else None,
        authenticator_selection=AuthenticatorSelectionCriteria(
            user_verification=UserVerificationRequirement.PREFERRED,
        ),
        timeout=300_000,
    )
    challenge_id = await _store_challenge("register", challenge, user_id=user_id)
    return {**json.loads(options_to_json(options)), "challenge_id": challenge_id}


async def registration_verify(user_id: str, email: str, challenge_id: str, credential: dict) -> dict:
    ch = await _pop_challenge(challenge_id, "register")
    if ch.get("user_id") != user_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Challenge does not belong to this user")
    try:
        verified = verify_registration_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(ch["challenge"]),
            expected_origin=rp_origins(),
            expected_rp_id=settings.webauthn_rp_id,
        )
    except Exception:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid passkey registration")
    doc = await _user_doc(user_id)
    passkeys = doc.get("passkeys", [])
    cred_id = bytes_to_base64url(verified.credential_id)
    if any(c["id"] == cred_id for c in passkeys):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Passkey already registered")
    passkeys.append(
        {
            "id": cred_id,
            "public_key": bytes_to_base64url(verified.credential_public_key),
            "sign_count": verified.sign_count,
            "transports": [str(t) for t in (credential.get("response", {}).get("transports") or [])],
            "created_at": utcnow(),
        }
    )
    doc["passkeys"] = passkeys
    await couch.db.put_doc(settings.couchdb_db, doc)
    return {"id": cred_id, "created_at": utcnow()}


async def list_passkeys(user_id: str) -> list[dict]:
    doc = await _user_doc(user_id)
    return [
        {"id": c["id"], "created_at": c.get("created_at"), "sign_count": c.get("sign_count", 0)}
        for c in doc.get("passkeys", [])
    ]


async def delete_passkey(user_id: str, cred_id: str) -> None:
    doc = await _user_doc(user_id)
    passkeys = doc.get("passkeys", [])
    if not any(c["id"] == cred_id for c in passkeys):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Passkey not found")
    doc["passkeys"] = [c for c in passkeys if c["id"] != cred_id]
    await couch.db.put_doc(settings.couchdb_db, doc)


async def _find_user_by_email(email: str) -> dict | None:
    matches = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": email})
    return matches[0] if matches else None


async def authentication_options(email: str) -> dict:
    user = await _find_user_by_email(email)
    if not user or not user.get("passkeys"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="No passkeys for this account")
    challenge = secrets.token_bytes(32)
    options = generate_authentication_options(
        rp_id=settings.webauthn_rp_id,
        challenge=challenge,
        allow_credentials=[_cred_descriptor(c) for c in user["passkeys"]],
        user_verification=UserVerificationRequirement.PREFERRED,
        timeout=300_000,
    )
    challenge_id = await _store_challenge("authenticate", challenge, email=email)
    return {**json.loads(options_to_json(options)), "challenge_id": challenge_id}


async def authentication_verify(email: str, challenge_id: str, credential: dict) -> dict:
    ch = await _pop_challenge(challenge_id, "authenticate")
    if (ch.get("email") or "").lower() != email.lower():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Challenge does not belong to this email")
    user = await _find_user_by_email(email)
    if not user or user.get("status") != "active":
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or passkey")
    cred_id = credential.get("id") or credential.get("rawId")
    cred = next((c for c in user.get("passkeys", []) if c["id"] == cred_id), None)
    if cred is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unknown passkey")
    try:
        verified = verify_authentication_response(
            credential=credential,
            expected_challenge=base64url_to_bytes(ch["challenge"]),
            expected_origin=rp_origins(),
            expected_rp_id=settings.webauthn_rp_id,
            credential_public_key=base64url_to_bytes(cred["public_key"]),
            credential_current_sign_count=cred.get("sign_count", 0),
        )
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid passkey assertion")
    cred["sign_count"] = verified.new_sign_count
    await couch.db.put_doc(settings.couchdb_db, user)
    return user
