import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status

from ...core import couch
from ...core.config import settings
from ...core.security import hash_password, verify_password
from ...core.totp import generate_secret, otpauth_url, verify_totp

INVITE_TTL_HOURS = 72
VALID_ROLES = {"admin", "trip_creator", "member", "guest"}
TRIP_ROLES = {"owner", "editor", "viewer"}


def new_token() -> str:
    return secrets.token_urlsafe(32)


def token_hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


async def find_invite_by_token(token: str) -> dict | None:
    matches = await couch.db.find_docs(settings.couchdb_db, {"type": "invite", "token_hash": token_hash(token)})
    return matches[0] if matches else None


async def create_invite(
    instance_id: str,
    email: str,
    role: str,
    created_by: str,
    trip_id: str | None = None,
    trip_role: str = "editor",
    require_approval: bool = False,
) -> tuple[dict, str]:
    if role not in VALID_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid role: {role}")
    if trip_id and trip_role not in TRIP_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid trip_role: {trip_role}")
    token = new_token()
    invite = {
        "_id": f"invite:{secrets.token_hex(8)}",
        "type": "invite",
        "instance_id": instance_id,
        "email": email,
        "role": role,
        "trip_id": trip_id,
        "trip_role": trip_role if trip_id else None,
        "token_hash": token_hash(token),
        "status": "pending_approval" if require_approval else "pending",
        "created_by": created_by,
        "created_at": utcnow(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=INVITE_TTL_HOURS)).isoformat(),
    }
    await couch.db.put_doc(settings.couchdb_db, invite)
    return invite, token


async def accept_invite(token: str, name: str, password: str, default_currency: str = "EUR") -> dict:
    invite = await find_invite_by_token(token)
    if not invite or invite["status"] not in ("pending",):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid, already used or not approved invite",
        )
    if datetime.fromisoformat(invite["expires_at"]) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invite expired")
    existing = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": invite["email"]})
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User with this email already exists")
    user_id = secrets.token_hex(8)
    user = {
        "_id": f"user:{user_id}",
        "type": "user",
        "email": invite["email"],
        "name": name,
        "password_hash": hash_password(password),
        "status": "active",
        "default_currency": default_currency.upper(),
        "created_at": utcnow(),
    }
    membership = {
        "_id": f"membership:{invite['instance_id']}:{user_id}",
        "type": "membership",
        "instance_id": invite["instance_id"],
        "user_id": user_id,
        "role": invite["role"],
    }
    invite["status"] = "accepted"
    invite["accepted_at"] = utcnow()
    await couch.db.put_doc(settings.couchdb_db, user)
    await couch.db.put_doc(settings.couchdb_db, membership)
    if invite.get("trip_id"):
        participant = {
            "_id": f"participant:{invite['trip_id']}:{user_id}",
            "type": "participant",
            "instance_id": invite["instance_id"],
            "trip_id": invite["trip_id"],
            "user_id": user_id,
            "role": invite.get("trip_role") or "editor",
            "payment_share": 1.0,
        }
        await couch.db.put_doc(settings.couchdb_db, participant)
    await couch.db.put_doc(settings.couchdb_db, invite)
    return user


async def bootstrap_admin(
    instance_id: str, email: str, name: str, password: str, default_currency: str = "EUR"
) -> dict:
    if not settings.bootstrap_token:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Bootstrap is disabled")
    existing_admins = await couch.db.find_docs(
        settings.couchdb_db, {"type": "membership", "instance_id": instance_id, "role": "admin"}
    )
    if existing_admins:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="An admin already exists for this instance")
    user_id = secrets.token_hex(8)
    user = {
        "_id": f"user:{user_id}",
        "type": "user",
        "email": email,
        "name": name,
        "password_hash": hash_password(password),
        "status": "active",
        "default_currency": default_currency.upper(),
        "created_at": utcnow(),
    }
    membership = {
        "_id": f"membership:{instance_id}:{user_id}",
        "type": "membership",
        "instance_id": instance_id,
        "user_id": user_id,
        "role": "admin",
    }
    await couch.db.put_doc(settings.couchdb_db, user)
    await couch.db.put_doc(settings.couchdb_db, membership)
    return user


async def create_user_direct(instance_id: str, email: str, name: str, password: str, role: str) -> dict:
    if role not in VALID_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid role: {role}")
    existing = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": email})
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="User with this email already exists")
    user_id = secrets.token_hex(8)
    user = {
        "_id": f"user:{user_id}",
        "type": "user",
        "email": email,
        "name": name,
        "password_hash": hash_password(password),
        "status": "active",
        "default_currency": "EUR",
        "created_at": utcnow(),
    }
    membership = {
        "_id": f"membership:{instance_id}:{user_id}",
        "type": "membership",
        "instance_id": instance_id,
        "user_id": user_id,
        "role": role,
    }
    await couch.db.put_doc(settings.couchdb_db, user)
    await couch.db.put_doc(settings.couchdb_db, membership)
    return user


async def set_user_status(user_id: str, status: str) -> dict:
    if status not in ("active", "suspended"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid status")
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user_id}")
    doc["status"] = status
    await couch.db.put_doc(settings.couchdb_db, doc)
    return doc


async def change_role(instance_id: str, user_id: str, role: str) -> dict:
    if role not in VALID_ROLES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid role: {role}")
    memberships = await couch.db.find_docs(
        settings.couchdb_db, {"type": "membership", "instance_id": instance_id, "user_id": user_id}
    )
    if not memberships:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Membership not found")
    membership = memberships[0]
    membership["role"] = role
    await couch.db.put_doc(settings.couchdb_db, membership)
    return membership


async def approve_invite(invite_id: str, instance_id: str) -> dict:
    invites = await couch.db.find_docs(
        settings.couchdb_db, {"type": "invite", "_id": invite_id, "instance_id": instance_id}
    )
    if not invites:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")
    invite = invites[0]
    if invite["status"] != "pending_approval":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Invite is not pending approval")
    invite["status"] = "pending"
    await couch.db.put_doc(settings.couchdb_db, invite)
    return invite


async def create_password_reset(email: str) -> tuple[str, bool]:
    users = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": email})
    if not users:
        return "", False
    user = users[0]
    token = new_token()
    reset = {
        "_id": f"password_reset:{secrets.token_hex(8)}",
        "type": "password_reset",
        "instance_id": user.get("instance_id", settings.default_instance),
        "user_id": user["_id"].removeprefix("user:"),
        "token_hash": token_hash(token),
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=24)).isoformat(),
        "created_at": utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, reset)
    return token, True


async def confirm_password_reset(token: str, password: str) -> dict:
    matches = await couch.db.find_docs(
        settings.couchdb_db, {"type": "password_reset", "token_hash": token_hash(token)}
    )
    if not matches:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid reset token")
    reset = matches[0]
    if datetime.fromisoformat(reset["expires_at"]) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Reset token expired")
    user = await couch.db.get_doc(settings.couchdb_db, f"user:{reset['user_id']}")
    user["password_hash"] = hash_password(password)
    await couch.db.put_doc(settings.couchdb_db, user)
    await couch.db.delete_doc(settings.couchdb_db, reset["_id"])
    return user


def user_totp_enabled(user_doc: dict) -> bool:
    return bool(user_doc.get("totp_enabled") and user_doc.get("totp_secret"))


async def setup_totp(user_id: str, email: str) -> dict:
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user_id}")
    if user_totp_enabled(doc):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="2FA is already enabled")
    # Idempotent: bei erneutem Aufruf (z. B. App neu geöffnet) bleibt das
    # pending Secret gleich, damit der Authenticator-Eintrag weiter passt.
    secret = doc.get("totp_pending_secret") or generate_secret()
    if not doc.get("totp_pending_secret"):
        doc["totp_pending_secret"] = secret
        await couch.db.put_doc(settings.couchdb_db, doc)
    return {"secret": secret, "otpauth_url": otpauth_url(secret, email)}


async def enable_totp(user_id: str, code: str) -> dict:
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user_id}")
    pending = doc.get("totp_pending_secret")
    if not pending:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="2FA setup not initiated")
    if not verify_totp(pending, code):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OTP code")
    doc["totp_secret"] = pending
    doc["totp_enabled"] = True
    doc.pop("totp_pending_secret", None)
    await couch.db.put_doc(settings.couchdb_db, doc)
    return doc


async def disable_totp(user_id: str, code: str | None, password: str | None) -> dict:
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user_id}")
    if not user_totp_enabled(doc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="2FA is not enabled")
    ok = (code and verify_totp(doc["totp_secret"], code)) or (
        password and verify_password(password, doc.get("password_hash", ""))
    )
    if not ok:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid OTP code or password")
    doc["totp_enabled"] = False
    doc.pop("totp_secret", None)
    doc.pop("totp_pending_secret", None)
    await couch.db.put_doc(settings.couchdb_db, doc)
    return doc


EMAIL_CHANGE_TTL_HOURS = 24


async def request_email_change(user_id: str, new_email: str, password: str) -> dict:
    from ...core.mail import mail_configured, send_mail

    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user_id}")
    if not verify_password(password, doc.get("password_hash", "")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    if not mail_configured():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="E-Mail-Versand ist nicht konfiguriert (SMTP) — E-Mail-Änderung nicht möglich",
        )
    existing = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": new_email})
    if existing:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already in use")
    token = new_token()
    change = {
        "_id": f"email_change:{secrets.token_hex(8)}",
        "type": "email_change",
        "user_id": user_id,
        "new_email": new_email,
        "token_hash": token_hash(token),
        "created_at": utcnow(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=EMAIL_CHANGE_TTL_HOURS)).isoformat(),
    }
    await couch.db.put_doc(settings.couchdb_db, change)
    send_mail(
        new_email,
        "Yotei E-Mail-Adresse bestätigen",
        f"Bestätige die neue E-Mail-Adresse: POST /v1/auth/email/confirm mit token={token} (24h gültig).",
    )
    return {"status": "confirmation_sent", "new_email": new_email}


async def confirm_email_change(token: str) -> dict:
    matches = await couch.db.find_docs(settings.couchdb_db, {"type": "email_change", "token_hash": token_hash(token)})
    if not matches:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid confirmation token")
    change = matches[0]
    if datetime.fromisoformat(change["expires_at"]) < datetime.now(timezone.utc):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Confirmation token expired")
    user = await couch.db.get_doc(settings.couchdb_db, f"user:{change['user_id']}")
    existing = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": change["new_email"]})
    if existing and existing[0]["_id"] != user["_id"]:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already in use")
    user["email"] = change["new_email"]
    await couch.db.put_doc(settings.couchdb_db, user)
    await couch.db.delete_doc(settings.couchdb_db, change["_id"])
    return {"status": "email_updated", "email": user["email"]}


async def create_notification(
    user_id: str, title: str, body: str, ntype: str = "info", data: dict | None = None
) -> dict:
    notif = {
        "_id": f"notification:{secrets.token_hex(8)}",
        "type": "notification",
        "user_id": user_id,
        "title": title,
        "body": body,
        "ntype": ntype,
        "data": data or {},
        "read": False,
        "created_at": utcnow(),
    }
    await couch.db.put_doc(settings.couchdb_db, notif)
    return notif


async def verify_login_totp(user_doc: dict, otp_code: str | None) -> None:
    if not user_totp_enabled(user_doc):
        return
    if not otp_code:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="otp_required")
    if not verify_totp(user_doc["totp_secret"], otp_code):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid OTP code")


async def upsert_oidc_user(instance_id: str, email: str, name: str) -> dict:
    users = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": email})
    if users:
        user = users[0]
        if user.get("status") != "active":
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is deactivated")
        if name and name != user.get("name"):
            user["name"] = name
            await couch.db.put_doc(settings.couchdb_db, user)
        user_id = user["_id"].removeprefix("user:")
        memberships = await couch.db.find_docs(
            settings.couchdb_db, {"type": "membership", "instance_id": instance_id, "user_id": user_id}
        )
        if not memberships:
            await couch.db.put_doc(
                settings.couchdb_db,
                {
                    "_id": f"membership:{instance_id}:{user_id}",
                    "type": "membership",
                    "instance_id": instance_id,
                    "user_id": user_id,
                    "role": settings.oidc_default_role,
                },
            )
        return user
    random_pw = secrets.token_urlsafe(24)
    return await create_user_direct(
        instance_id, email, name or email, random_pw, settings.oidc_default_role
    )
