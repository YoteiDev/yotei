from fastapi import HTTPException, status
from pydantic import BaseModel

from .config import settings


class User(BaseModel):
    id: str
    name: str
    roles: dict[str, str] = {}


DEV_USER = User(id="dev-user", name="Dev User", roles={})


async def get_current_user() -> User:
    if settings.dev_insecure_auth:
        return DEV_USER
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Authentication is not configured yet (session/OIDC/passkeys)",
    )
