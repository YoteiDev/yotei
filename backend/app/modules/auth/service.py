import hashlib
import secrets
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status

from ...core import couch
from ...core.config import settings
from ...core.security import hash_password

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
        "status": "pending",
        "created_by": created_by,
        "created_at": utcnow(),
        "expires_at": (datetime.now(timezone.utc) + timedelta(hours=INVITE_TTL_HOURS)).isoformat(),
    }
    await couch.db.put_doc(settings.couchdb_db, invite)
    return invite, token


async def accept_invite(token: str, name: str, password: str, default_currency: str = "EUR") -> dict:
    invite = await find_invite_by_token(token)
    if not invite or invite["status"] != "pending":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid or already used invite")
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
