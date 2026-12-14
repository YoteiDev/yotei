import hmac
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.deps import get_instance_id, require_instance_role
from ...core.security import create_access_token, verify_password
from ..trips import service as trips_service
from .schemas import (
    BootstrapRequest,
    InviteAccept,
    InviteCreate,
    InvitePublic,
    LoginRequest,
    TokenResponse,
    UserPrefs,
    UserPublic,
)
from .service import accept_invite, bootstrap_admin, create_invite

router = APIRouter(prefix="/v1/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest) -> TokenResponse:
    matches = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": payload.email})
    if not matches or not verify_password(payload.password, matches[0].get("password_hash", "")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    user = matches[0]
    if user.get("status") != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is not active")
    user_id = user["_id"].removeprefix("user:")
    return TokenResponse(access_token=create_access_token(user_id))


@router.get("/me", response_model=UserPublic)
async def me(user: User = Depends(get_current_user)) -> UserPublic:
    return UserPublic(
        id=user.id,
        email=user.email,
        name=user.name,
        status=user.status,
        default_currency=user.default_currency,
        roles=user.roles,
    )


@router.get("/me/prefs", response_model=UserPrefs)
async def get_prefs(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> UserPrefs:
    prefs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "user_pref", "instance_id": instance_id, "user_id": user.id}
    )
    selected = prefs[0].get("selected_trip_id") if prefs else None
    if not selected:
        active = await trips_service.active_trip(instance_id, date.today())
        selected = active["_id"] if active else None
    return UserPrefs(selected_trip_id=selected)


@router.put("/me/prefs", response_model=UserPrefs)
async def put_prefs(
    payload: UserPrefs,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> UserPrefs:
    doc = {
        "_id": f"user_pref:{instance_id}:{user.id}",
        "type": "user_pref",
        "instance_id": instance_id,
        "user_id": user.id,
        "selected_trip_id": payload.selected_trip_id,
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return payload


@router.post("/bootstrap", response_model=UserPublic, status_code=201)
async def bootstrap(payload: BootstrapRequest) -> UserPublic:
    if not hmac.compare_digest(payload.bootstrap_token, settings.bootstrap_token):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid bootstrap token")
    user = await bootstrap_admin(
        payload.instance_id, payload.email, payload.name, payload.password, payload.default_currency
    )
    user_id = user["_id"].removeprefix("user:")
    return UserPublic(
        id=user_id,
        email=user["email"],
        name=user["name"],
        status=user["status"],
        default_currency=user["default_currency"],
        roles={payload.instance_id: "admin"},
    )


@router.post("/invites", response_model=InvitePublic, status_code=201)
async def create_invite_endpoint(
    payload: InviteCreate,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> InvitePublic:
    invite, _token = await create_invite(instance_id, payload.email, payload.role, created_by=_admin.id)
    return InvitePublic(
        id=invite["_id"],
        email=invite["email"],
        role=invite["role"],
        status=invite["status"],
        expires_at=invite["expires_at"],
        created_at=invite["created_at"],
    )


@router.get("/invites", response_model=list[InvitePublic])
async def list_invites(
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> list[InvitePublic]:
    invites = await couch.db.find_docs(
        settings.couchdb_db, {"type": "invite", "instance_id": instance_id}
    )
    return [
        InvitePublic(
            id=i["_id"],
            email=i["email"],
            role=i["role"],
            status=i["status"],
            expires_at=i["expires_at"],
            created_at=i["created_at"],
        )
        for i in invites
    ]


@router.post("/invites/{invite_id}/revoke")
async def revoke_invite(
    invite_id: str,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    invites = await couch.db.find_docs(
        settings.couchdb_db, {"type": "invite", "instance_id": instance_id, "_id": invite_id}
    )
    if not invites:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")
    invite = invites[0]
    invite["status"] = "revoked"
    await couch.db.put_doc(settings.couchdb_db, invite)
    return {"status": "revoked", "id": invite_id}


@router.post("/invites/accept", response_model=TokenResponse)
async def accept_invite_endpoint(payload: InviteAccept) -> TokenResponse:
    user = await accept_invite(payload.token, payload.name, payload.password, payload.default_currency)
    return TokenResponse(access_token=create_access_token(user["_id"].removeprefix("user:")))
