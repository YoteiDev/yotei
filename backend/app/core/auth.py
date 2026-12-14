from fastapi import Depends, HTTPException, Request, status
from pydantic import BaseModel

from . import couch
from .config import settings
from .security import decode_access_token


class User(BaseModel):
    id: str
    email: str
    name: str
    status: str
    default_currency: str = "EUR"
    roles: dict[str, str] = {}


DEV_USER = User(
    id="dev-user",
    email="dev@localhost",
    name="Dev User",
    status="active",
    roles={"default": "admin"},
)


async def load_roles(user_id: str) -> dict[str, str]:
    memberships = await couch.db.find_docs(settings.couchdb_db, {"type": "membership", "user_id": user_id})
    return {m["instance_id"]: m["role"] for m in memberships}


def extract_token(request: Request) -> str | None:
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.cookies.get("yotei_token")


async def get_current_user(request: Request) -> User:
    if settings.dev_insecure_auth:
        return DEV_USER
    token = extract_token(request)
    if not token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Not authenticated")
    payload = decode_access_token(token)
    user_id = payload.get("sub", "")
    try:
        doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user_id}")
    except Exception:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User not found")
    if doc.get("status") != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is not active")
    roles = await load_roles(user_id)
    return User(
        id=user_id,
        email=doc.get("email", ""),
        name=doc.get("name", ""),
        status=doc["status"],
        default_currency=doc.get("default_currency", "EUR"),
        roles=roles,
    )


CurrentUser = Depends(get_current_user)
