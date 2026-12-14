from fastapi import APIRouter, Depends, Form, HTTPException, Request, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.security import create_access_token, verify_password
from ..auth.service import create_invite

router = APIRouter(prefix="/admin", tags=["admin-panel"])
templates = Jinja2Templates(directory="app/templates")


async def require_admin(request: Request) -> User:
    user = await get_current_user(request)
    if user.roles.get(settings.default_instance) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user


@router.get("/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(request, "login.html", {})


@router.post("/login")
async def login_submit(email: str = Form(...), password: str = Form(...)):
    matches = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": email})
    if not matches or not verify_password(password, matches[0].get("password_hash", "")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password")
    user_doc = matches[0]
    if user_doc.get("status") != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is not active")
    token = create_access_token(user_doc["_id"].removeprefix("user:"))
    redirect = RedirectResponse(url="/admin/", status_code=status.HTTP_303_SEE_OTHER)
    redirect.set_cookie("yotei_token", token, httponly=True, samesite="lax")
    return redirect


@router.get("/logout")
async def logout():
    redirect = RedirectResponse(url="/admin/login", status_code=status.HTTP_303_SEE_OTHER)
    redirect.delete_cookie("yotei_token")
    return redirect


@router.get("/", response_class=HTMLResponse)
async def dashboard(request: Request, admin: User = Depends(require_admin)):
    instance = settings.default_instance
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance})
    ideas = await couch.db.find_docs(settings.couchdb_db, {"type": "idea", "instance_id": instance})
    users = await couch.db.find_docs(settings.couchdb_db, {"type": "user"})
    return templates.TemplateResponse(
        request,
        "dashboard.html",
        {
            "user": admin,
            "stats": {"trips": len(trips), "ideas": len(ideas), "users": len(users)},
        },
    )


@router.get("/users", response_class=HTMLResponse)
async def users_page(request: Request, admin: User = Depends(require_admin)):
    instance = settings.default_instance
    invites = await couch.db.find_docs(settings.couchdb_db, {"type": "invite", "instance_id": instance})
    memberships = await couch.db.find_docs(
        settings.couchdb_db, {"type": "membership", "instance_id": instance}
    )
    user_docs = await couch.db.find_docs(settings.couchdb_db, {"type": "user"})
    users_by_id = {u["_id"].removeprefix("user:"): u for u in user_docs}
    members = [
        {**users_by_id.get(m["user_id"], {}), "role": m["role"], "membership_id": m["_id"]}
        for m in memberships
    ]
    return templates.TemplateResponse(
        request,
        "users.html",
        {"user": admin, "invites": invites, "members": members, "roles": ["admin", "member", "viewer"]},
    )


@router.post("/users/invite", response_class=HTMLResponse)
async def invite_user(
    request: Request,
    email: str = Form(...),
    role: str = Form("member"),
    admin: User = Depends(require_admin),
):
    invite, token = await create_invite(settings.default_instance, email, role, created_by=admin.id)
    return templates.TemplateResponse(
        request,
        "invite_created.html",
        {
            "user": admin,
            "email": email,
            "role": role,
            "link": "/v1/auth/invites/accept",
            "token": token,
        },
    )


@router.post("/invites/{invite_id}/revoke")
async def revoke_invite_page(invite_id: str, admin: User = Depends(require_admin)):
    invites = await couch.db.find_docs(
        settings.couchdb_db,
        {"type": "invite", "instance_id": settings.default_instance, "_id": invite_id},
    )
    if not invites:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invite not found")
    invites[0]["status"] = "revoked"
    await couch.db.put_doc(settings.couchdb_db, invites[0])
    return RedirectResponse(url="/admin/users", status_code=status.HTTP_303_SEE_OTHER)
