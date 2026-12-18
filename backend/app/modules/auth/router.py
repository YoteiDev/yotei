import hmac
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse

from ...core import couch
from ...core.auth import User, extract_token, get_current_user, load_roles, revoke_token
from ...core.config import settings
from ...core.deps import get_instance_id, require_instance_role
from ...core.mail import mail_configured, send_mail
from ...core.security import create_access_token, decode_access_token, hash_password, verify_password
from ...core.storage import get_storage
from ..trips import service as trips_service
from . import passkeys, service
from .schemas import (
    BootstrapRequest,
    EmailChangeConfirm,
    EmailChangeRequest,
    InviteAccept,
    InviteCreate,
    InvitePublic,
    LoginRequest,
    NotificationItem,
    NotificationPrefs,
    PasskeyConfig,
    PasskeyLoginOptionsRequest,
    PasskeyLoginRequest,
    PasskeyPublic,
    PasskeyRegisterRequest,
    PasswordChange,
    PasswordResetConfirm,
    PasswordResetRequest,
    ProfileUpdate,
    ServerConfig,
    TokenResponse,
    TwoFaDisable,
    TwoFaEnable,
    TwoFaSetup,
    TwoFaStatus,
    UserAdminPublic,
    UserAdminUpdate,
    UserCreate,
    UserPrefs,
    UserPublic,
    UserSearchResult,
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
    await service.verify_login_totp(user, payload.otp_code)
    user_id = user["_id"].removeprefix("user:")
    return TokenResponse(access_token=create_access_token(user_id))


@router.get("/me/2fa", response_model=TwoFaStatus)
async def get_2fa_status(user: User = Depends(get_current_user)) -> TwoFaStatus:
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user.id}")
    return TwoFaStatus(enabled=service.user_totp_enabled(doc))


@router.post("/me/2fa/setup", response_model=TwoFaSetup)
async def setup_2fa(user: User = Depends(get_current_user)) -> TwoFaSetup:
    result = await service.setup_totp(user.id, user.email)
    return TwoFaSetup(secret=result["secret"], otpauth_url=result["otpauth_url"])


@router.post("/me/2fa/enable", response_model=TwoFaStatus)
async def enable_2fa(payload: TwoFaEnable, user: User = Depends(get_current_user)) -> TwoFaStatus:
    await service.enable_totp(user.id, payload.code)
    return TwoFaStatus(enabled=True)


@router.post("/me/2fa/disable", response_model=TwoFaStatus)
async def disable_2fa(payload: TwoFaDisable, user: User = Depends(get_current_user)) -> TwoFaStatus:
    await service.disable_totp(user.id, payload.code, payload.password)
    return TwoFaStatus(enabled=False)


@router.get("/passkey/config", response_model=PasskeyConfig)
async def passkey_config() -> PasskeyConfig:
    return PasskeyConfig(rp_id=settings.webauthn_rp_id, rp_name=settings.webauthn_rp_name)


@router.post("/passkey/setup/options")
async def passkey_register_options(user: User = Depends(get_current_user)) -> dict:
    return await passkeys.registration_options(user.id, user.email)


@router.post("/passkey/setup", response_model=PasskeyPublic, status_code=201)
async def passkey_register(payload: PasskeyRegisterRequest, user: User = Depends(get_current_user)) -> PasskeyPublic:
    result = await passkeys.registration_verify(user.id, user.email, payload.challenge_id, payload.credential)
    return PasskeyPublic(id=result["id"], created_at=result["created_at"])


@router.get("/me/passkeys", response_model=list[PasskeyPublic])
async def passkey_list(user: User = Depends(get_current_user)) -> list[PasskeyPublic]:
    return [PasskeyPublic(**p) for p in await passkeys.list_passkeys(user.id)]


@router.delete("/me/passkeys/{cred_id}")
async def passkey_delete(cred_id: str, user: User = Depends(get_current_user)) -> dict:
    await passkeys.delete_passkey(user.id, cred_id)
    return {"status": "deleted", "id": cred_id}


@router.post("/passkey/login/options")
async def passkey_login_options(payload: PasskeyLoginOptionsRequest) -> dict:
    return await passkeys.authentication_options(payload.email)


@router.post("/passkey/login")
async def passkey_login(payload: PasskeyLoginRequest, web: int = 0):
    user = await passkeys.authentication_verify(payload.email, payload.challenge_id, payload.credential)
    token = create_access_token(user["_id"].removeprefix("user:"))
    if web:
        resp = RedirectResponse(url="/admin/", status_code=status.HTTP_303_SEE_OTHER)
        resp.set_cookie("yotei_token", token, httponly=True, samesite="lax")
        return resp
    return TokenResponse(access_token=token)


@router.get("/me", response_model=UserPublic)
async def me(user: User = Depends(get_current_user)) -> UserPublic:
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user.id}")
    return UserPublic(
        id=user.id,
        email=user.email,
        name=user.name,
        status=user.status,
        default_currency=user.default_currency,
        roles=user.roles,
        avatar_url=doc.get("avatar_url"),
        totp_enabled=service.user_totp_enabled(doc),
    )


@router.get("/me/prefs", response_model=UserPrefs)
async def get_prefs(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> UserPrefs:
    prefs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "user_pref", "instance_id": instance_id, "user_id": user.id}
    )
    if prefs:
        stored = prefs[0].get("prefs", {})
        return UserPrefs(
            selected_trip_id=stored.get("selected_trip_id"),
            home_tab=stored.get("home_tab"),
            theme=stored.get("theme"),
        )
    active = await trips_service.active_trip(instance_id, date.today())
    return UserPrefs(selected_trip_id=active["_id"] if active else None)


@router.put("/me/prefs", response_model=UserPrefs)
async def put_prefs(
    payload: UserPrefs,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> UserPrefs:
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "user_pref", "instance_id": instance_id, "user_id": user.id}
    )
    doc = docs[0] if docs else {
        "_id": f"user_pref:{instance_id}:{user.id}",
        "type": "user_pref",
        "instance_id": instance_id,
        "user_id": user.id,
    }
    prefs = doc.get("prefs", {})
    if payload.selected_trip_id is not None:
        prefs["selected_trip_id"] = payload.selected_trip_id
    if payload.home_tab is not None:
        prefs["home_tab"] = payload.home_tab
    if payload.theme is not None:
        prefs["theme"] = payload.theme
    doc["prefs"] = prefs
    await couch.db.put_doc(settings.couchdb_db, doc)
    return UserPrefs(
        selected_trip_id=prefs.get("selected_trip_id"),
        home_tab=prefs.get("home_tab"),
        theme=prefs.get("theme"),
    )


@router.get("/server-config", response_model=ServerConfig)
async def server_config() -> ServerConfig:
    from ...core.mail import mail_configured

    return ServerConfig(mail_configured=mail_configured(), oidc_enabled=settings.oidc_enabled)


@router.post("/me/email/change")
async def email_change(payload: EmailChangeRequest, user: User = Depends(get_current_user)) -> dict:
    return await service.request_email_change(user.id, payload.new_email, payload.password)


@router.post("/email/confirm")
async def email_confirm(payload: EmailChangeConfirm) -> dict:
    return await service.confirm_email_change(payload.token)


@router.post("/me/password")
async def change_password(
    payload: PasswordChange,
    user: User = Depends(get_current_user),
):
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user.id}")
    if not verify_password(payload.current_password, doc.get("password_hash", "")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Current password is incorrect")
    if len(payload.new_password) < 10:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Password must be at least 10 characters")
    doc["password_hash"] = hash_password(payload.new_password)
    await couch.db.put_doc(settings.couchdb_db, doc)
    return {"status": "password_updated"}


@router.post("/logout")
async def logout(request: Request, user: User = Depends(get_current_user)):
    token = extract_token(request)
    payload = decode_access_token(token) if token else {}
    await revoke_token(payload.get("jti", ""), user.id)
    return {"status": "logged_out"}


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
    user: User = Depends(get_current_user),
) -> InvitePublic:
    is_admin = user.roles.get(instance_id) == "admin"
    require_approval = False
    if not is_admin:
        if payload.trip_id is None:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only admins can create server-wide invites",
            )
        if payload.trip_role != "viewer":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Trip owners can only invite guests (viewer); editor invites need an admin",
            )
        from ..trips import service as trips_service

        trip = await trips_service.get_trip_or_404(payload.trip_id, instance_id)
        role = await trips_service.trip_role(user, trip)
        if role != "owner":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Only the trip owner can invite to this trip",
            )
        require_approval = True
    invite, _token = await create_invite(
        instance_id, payload.email, payload.role, created_by=user.id,
        trip_id=payload.trip_id, trip_role=payload.trip_role, require_approval=require_approval,
    )
    if mail_configured():
        send_mail(
            payload.email,
            "Yotei Einladung",
            "Du wurdest eingeladen. Annahme: POST /v1/auth/invites/accept (Token wird separat mitgeteilt).",
        )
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


@router.get("/users", response_model=list[UserAdminPublic])
async def list_users(
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> list[UserAdminPublic]:
    users = await couch.db.find_docs(settings.couchdb_db, {"type": "user"})
    memberships = await couch.db.find_docs(
        settings.couchdb_db, {"type": "membership", "instance_id": instance_id}
    )
    role_by_user = {m["user_id"]: m["role"] for m in memberships}
    participants = await couch.db.find_docs(settings.couchdb_db, {"type": "participant"})
    trips_by_user: dict[str, int] = {}
    for p in participants:
        trips_by_user[p["user_id"]] = trips_by_user.get(p["user_id"], 0) + 1
    return [
        UserAdminPublic(
            id=u["_id"].removeprefix("user:"),
            email=u["email"],
            name=u.get("name", ""),
            status=u.get("status", "active"),
            avatar_url=u.get("avatar_url"),
            role=role_by_user.get(u["_id"].removeprefix("user:"), "-"),
            trips_count=trips_by_user.get(u["_id"].removeprefix("user:"), 0),
        )
        for u in users
    ]


@router.post("/users", response_model=UserAdminPublic, status_code=201)
async def create_user_admin(
    payload: UserCreate,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> UserAdminPublic:
    user = await service.create_user_direct(
        instance_id, payload.email, payload.name, payload.password, payload.role
    )
    return UserAdminPublic(
        id=user["_id"].removeprefix("user:"),
        email=user["email"],
        name=user["name"],
        status=user["status"],
        role=payload.role,
        trips_count=0,
    )


@router.patch("/users/{user_id}", response_model=UserAdminPublic)
async def update_user_admin(
    user_id: str,
    payload: UserAdminUpdate,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> UserAdminPublic:
    if payload.status:
        user = await service.set_user_status(user_id, payload.status)
    else:
        user = await couch.db.get_doc(settings.couchdb_db, f"user:{user_id}")
    role = None
    if payload.role:
        membership = await service.change_role(instance_id, user_id, payload.role)
        role = membership["role"]
    else:
        memberships = await couch.db.find_docs(
            settings.couchdb_db, {"type": "membership", "instance_id": instance_id, "user_id": user_id}
        )
        role = memberships[0]["role"] if memberships else "-"
    return UserAdminPublic(
        id=user_id,
        email=user["email"],
        name=user.get("name", ""),
        status=user["status"],
        avatar_url=user.get("avatar_url"),
        role=role,
        trips_count=0,
    )


@router.post("/users/{user_id}/deactivate")
async def deactivate_user(
    user_id: str,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    user = await service.set_user_status(user_id, "suspended")
    return {"id": user_id, "status": user["status"]}


@router.post("/users/{user_id}/reactivate")
async def reactivate_user(
    user_id: str,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    user = await service.set_user_status(user_id, "active")
    return {"id": user_id, "status": user["status"]}


@router.post("/invites/{invite_id}/approve")
async def approve_invite_endpoint(
    invite_id: str,
    instance_id: str = Depends(get_instance_id),
    _admin: User = Depends(require_instance_role("admin")),
) -> dict:
    invite = await service.approve_invite(invite_id, instance_id)
    return {"id": invite_id, "status": invite["status"]}


@router.post("/password-reset/request", status_code=202)
async def password_reset_request(payload: PasswordResetRequest) -> dict:
    token, found = await service.create_password_reset(payload.email)
    if found and mail_configured():
        send_mail(
            payload.email,
            "Yotei Passwort-Reset",
            f"Reset-Token (24h gültig): {token}\nPOST /v1/auth/password-reset/confirm mit token + password",
        )
    return {"detail": "If the email exists, a reset link was sent"}


@router.post("/password-reset/confirm")
async def password_reset_confirm(payload: PasswordResetConfirm) -> dict:
    user = await service.confirm_password_reset(payload.token, payload.password)
    return {"id": user["_id"], "status": "password_updated"}


@router.get("/oidc/login")
async def oidc_login(request: Request):
    from .oidc import authorize_url

    url = await authorize_url()
    accept = request.headers.get("accept", "")
    if "text/html" in accept:
        # Browser/WebView: HTTP-302 auf externe IdP-Seite schlägt im WebView mit
        # ERR_CACHE_MISS fehl — stattdessen HTML-Seite mit JS-Weiterleitung.
        return HTMLResponse(
            "<!doctype html><html><head>"
            f'<meta http-equiv="refresh" content="0; url={url}">'
            "</head><body>"
            f'<script>window.location.replace("{url}");</script>'
            f'<p>Weiterleitung zum Login… <a href="{url}">manuell öffnen</a></p>'
            "</body></html>"
        )
    return RedirectResponse(url)


@router.get("/oidc/callback")
async def oidc_callback(
    code: str,
    web: int = 0,
    instance_id: str = Depends(get_instance_id),
):
    from .oidc import exchange_code

    payload = await exchange_code(code)
    email = payload.get("email")
    if not email:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OIDC token has no email")
    user = await service.upsert_oidc_user(instance_id, email, payload.get("name") or "")
    token = create_access_token(user["_id"].removeprefix("user:"))
    if web:
        resp = RedirectResponse(url="/admin/", status_code=status.HTTP_303_SEE_OTHER)
        resp.set_cookie("yotei_token", token, httponly=True, samesite="lax")
        return resp
    return TokenResponse(access_token=token)


@router.patch("/me", response_model=UserPublic)
async def update_me(
    payload: ProfileUpdate,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> UserPublic:
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user.id}")
    if payload.name is not None:
        doc["name"] = payload.name
    if payload.default_currency is not None:
        doc["default_currency"] = payload.default_currency.upper()
    await couch.db.put_doc(settings.couchdb_db, doc)
    roles = await load_roles(user.id)
    return UserPublic(
        id=user.id,
        email=doc["email"],
        name=doc["name"],
        status=doc["status"],
        default_currency=doc.get("default_currency", "EUR"),
        roles=roles,
        avatar_url=doc.get("avatar_url"),
    )


@router.post("/me/avatar")
async def upload_avatar(
    file: UploadFile,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> dict:
    content_type = file.content_type or "application/octet-stream"
    if not content_type.startswith("image/"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Avatar must be an image")
    content = await file.read()
    key = f"{instance_id}/avatars/{user.id}-{file.filename or 'avatar'}"
    storage = get_storage()
    await storage.put(key, content, content_type)
    url = storage.url(key)
    doc = await couch.db.get_doc(settings.couchdb_db, f"user:{user.id}")
    doc["avatar_url"] = url
    await couch.db.put_doc(settings.couchdb_db, doc)
    return {"avatar_url": url}


@router.get("/me/inbox", response_model=list[NotificationItem])
async def inbox(user: User = Depends(get_current_user)) -> list[NotificationItem]:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "notification", "user_id": user.id})
    docs.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    return [
        NotificationItem(
            id=d["_id"], title=d["title"], body=d["body"], ntype=d.get("ntype", "info"),
            data=d.get("data", {}), read=d.get("read", False), created_at=d["created_at"],
        )
        for d in docs
    ]


@router.post("/me/inbox/read-all")
async def inbox_read_all(user: User = Depends(get_current_user)) -> dict:
    docs = await couch.db.find_docs(settings.couchdb_db, {"type": "notification", "user_id": user.id, "read": False})
    for d in docs:
        d["read"] = True
        await couch.db.put_doc(settings.couchdb_db, d)
    return {"status": "read", "count": len(docs)}


@router.post("/me/inbox/{notif_id}/read")
async def inbox_read(notif_id: str, user: User = Depends(get_current_user)) -> dict:
    doc = await couch.db.get_doc(settings.couchdb_db, notif_id)
    if doc.get("user_id") != user.id:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    doc["read"] = True
    await couch.db.put_doc(settings.couchdb_db, doc)
    return {"status": "read", "id": notif_id}


@router.get("/users/search", response_model=list[UserSearchResult])
async def search_users(q: str = "", user: User = Depends(get_current_user)) -> list[UserSearchResult]:
    if len(q) < 2:
        return []
    users = await couch.db.find_docs(settings.couchdb_db, {"type": "user"})
    ql = q.lower()
    matches = [u for u in users if ql in (u.get("email") or "").lower() or ql in (u.get("name") or "").lower()]
    matches.sort(key=lambda u: u.get("email", ""))
    return [
        UserSearchResult(id=u["_id"].removeprefix("user:"), email=u["email"], name=u.get("name", ""))
        for u in matches[:10]
    ]


@router.get("/me/notifications", response_model=NotificationPrefs)
async def get_notifications(
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> NotificationPrefs:
    prefs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "user_pref", "instance_id": instance_id, "user_id": user.id}
    )
    if prefs and prefs[0].get("notifications"):
        return NotificationPrefs(**prefs[0]["notifications"])
    return NotificationPrefs()


@router.put("/me/notifications", response_model=NotificationPrefs)
async def put_notifications(
    payload: NotificationPrefs,
    instance_id: str = Depends(get_instance_id),
    user: User = Depends(get_current_user),
) -> NotificationPrefs:
    prefs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "user_pref", "instance_id": instance_id, "user_id": user.id}
    )
    if prefs:
        doc = prefs[0]
    else:
        doc = {
            "_id": f"user_pref:{instance_id}:{user.id}",
            "type": "user_pref",
            "instance_id": instance_id,
            "user_id": user.id,
        }
    doc["notifications"] = payload.model_dump()
    await couch.db.put_doc(settings.couchdb_db, doc)
    return payload
