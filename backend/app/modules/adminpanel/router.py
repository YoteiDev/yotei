import json

from fastapi import APIRouter, Depends, Form, HTTPException, Request, UploadFile, status
from fastapi.responses import HTMLResponse, RedirectResponse, Response
from fastapi.templating import Jinja2Templates

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings
from ...core.security import create_access_token, verify_password
from ..admin import service as admin_service
from ..auth import service as auth_service

router = APIRouter(tags=["admin-panel"])

templates = Jinja2Templates(directory="app/templates")


async def require_admin(request: Request) -> User:
    user = await get_current_user(request)
    if user.roles.get(settings.default_instance) != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Admin role required")
    return user


def redirect(url: str) -> RedirectResponse:
    return RedirectResponse(url=url, status_code=status.HTTP_303_SEE_OTHER)


@router.get("/status", response_class=HTMLResponse)
async def status_page(request: Request):
    from ..statuspage import service as status_service

    info = await status_service.public_status()
    return templates.TemplateResponse(request, "status.html", {"status": info})


@router.get("/v1/status")
async def status_json():
    from ..statuspage import service as status_service

    return await status_service.public_status()


@router.get("/invite/{token}", response_class=HTMLResponse)
async def public_invite_page(request: Request, token: str):
    from datetime import datetime, timezone

    context = {
        "valid": False, "error": None, "token": token,
        "email": "", "trip_title": "", "trip_role": "", "expires_at": "",
    }
    invite = await auth_service.find_invite_by_token(token)
    if invite and invite.get("status") in ("pending", "pending_approval"):
        if datetime.fromisoformat(invite["expires_at"]) > datetime.now(timezone.utc):
            context.update(
                valid=True,
                email=invite.get("email", ""),
                trip_role=invite.get("trip_role") or "-",
                expires_at=invite["expires_at"],
            )
            if invite.get("trip_id"):
                try:
                    trip = await couch.db.get_doc(settings.couchdb_db, invite["trip_id"])
                    context["trip_title"] = trip.get("title", "")
                except LookupError:
                    pass
    return templates.TemplateResponse(request, "invite.html", context)


@router.post("/invite/{token}", response_class=HTMLResponse)
async def public_invite_submit(
    request: Request,
    token: str,
    name: str = Form(...),
    password: str = Form(...),
    default_currency: str = Form("EUR"),
):
    def render(error: str | None = None):
        return templates.TemplateResponse(
            request,
            "invite.html",
            {"valid": error is None, "error": error, "token": token,
             "email": "", "trip_title": "", "trip_role": "", "expires_at": ""},
        )

    try:
        await auth_service.accept_invite(token, name, password, default_currency)
    except HTTPException as e:
        return render(str(e.detail))
    except Exception:
        return render("Einladung annehmen fehlgeschlagen — bitte erneut versuchen.")
    return redirect(f"/invite/{token}/success")


@router.get("/invite/{token}/success", response_class=HTMLResponse)
async def public_invite_success(request: Request, token: str):
    return templates.TemplateResponse(request, "invite_success.html", {})


@router.get("/admin/login", response_class=HTMLResponse)
async def login_page(request: Request):
    return templates.TemplateResponse(
        request, "login.html", {"oidc_enabled": settings.oidc_enabled, "error": None, "otp_required": False}
    )


@router.post("/admin/login", response_class=HTMLResponse)
async def login_submit(request: Request, email: str = Form(...), password: str = Form(...), otp: str = Form("")):
    def login_page(error: str | None = None, otp_required: bool = False) -> HTMLResponse:
        return templates.TemplateResponse(
            request,
            "login.html",
            {
                "oidc_enabled": settings.oidc_enabled,
                "error": error,
                "otp_required": otp_required,
                "email": email,
            },
        )

    matches = await couch.db.find_docs(settings.couchdb_db, {"type": "user", "email": email})
    if not matches or not verify_password(password, matches[0].get("password_hash", "")):
        return login_page("E-Mail oder Passwort falsch.")
    user_doc = matches[0]
    if user_doc.get("status") != "active":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="User is not active")
    if auth_service.user_totp_enabled(user_doc):
        from ...core.totp import verify_totp

        if not otp:
            return login_page("Zwei-Faktor-Code erforderlich.", otp_required=True)
        if not verify_totp(user_doc["totp_secret"], otp):
            return login_page("Ungültiger Zwei-Faktor-Code.", otp_required=True)
    token = create_access_token(user_doc["_id"].removeprefix("user:"))
    resp = redirect("/admin/")
    resp.set_cookie("yotei_token", token, httponly=True, samesite="lax")
    return resp


@router.get("/admin/login/oidc")
async def login_oidc():
    if not settings.oidc_enabled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OIDC is not enabled")
    return redirect("/v1/auth/oidc/login?web=1")


@router.get("/admin/logout")
async def logout():
    resp = redirect("/admin/login")
    resp.delete_cookie("yotei_token")
    return resp


@router.get("/admin/", response_class=HTMLResponse)
async def dashboard(request: Request, admin: User = Depends(require_admin)):
    instance = settings.default_instance
    counts = {}
    for doc_type in ("user", "trip", "poi", "expense", "appointment", "packing_list", "media", "rating", "idea"):
        if doc_type == "user":
            docs = await couch.db.find_docs(settings.couchdb_db, {"type": "user"})
        else:
            docs = await couch.db.find_docs(settings.couchdb_db, {"type": doc_type, "instance_id": instance})
        counts[doc_type] = len(docs)
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance})
    phases = {}
    for t in trips:
        phases[t.get("phase", "planning")] = phases.get(t.get("phase", "planning"), 0) + 1
    return templates.TemplateResponse(
        request, "dashboard.html", {"user": admin, "counts": counts, "phases": phases, "trips": trips}
    )


@router.get("/admin/users", response_class=HTMLResponse)
async def users_page(request: Request, admin: User = Depends(require_admin)):
    instance = settings.default_instance
    users = await couch.db.find_docs(settings.couchdb_db, {"type": "user"})
    memberships = await couch.db.find_docs(
        settings.couchdb_db, {"type": "membership", "instance_id": instance}
    )
    invites = await couch.db.find_docs(settings.couchdb_db, {"type": "invite", "instance_id": instance})
    role_by_user = {m["user_id"]: m["role"] for m in memberships}
    roles = ["admin", "trip_creator", "member", "guest"]
    return templates.TemplateResponse(
        request,
        "users.html",
        {"user": admin, "users": users, "role_by_user": role_by_user, "invites": invites, "roles": roles},
    )


@router.post("/admin/users")
async def create_user_page(
    email: str = Form(...),
    name: str = Form(...),
    password: str = Form(...),
    role: str = Form("member"),
    admin: User = Depends(require_admin),
):
    await auth_service.create_user_direct(settings.default_instance, email, name, password, role)
    return redirect("/admin/users")


@router.post("/admin/users/{user_id}/deactivate")
async def deactivate_page(user_id: str, admin: User = Depends(require_admin)):
    await auth_service.set_user_status(user_id, "suspended")
    return redirect("/admin/users")


@router.post("/admin/users/{user_id}/reactivate")
async def reactivate_page(user_id: str, admin: User = Depends(require_admin)):
    await auth_service.set_user_status(user_id, "active")
    return redirect("/admin/users")


@router.post("/admin/users/{user_id}/role")
async def change_role_page(user_id: str, role: str = Form(...), admin: User = Depends(require_admin)):
    await auth_service.change_role(settings.default_instance, user_id, role)
    return redirect("/admin/users")


@router.post("/admin/users/invite")
async def invite_page(
    request: Request,
    email: str = Form(...),
    role: str = Form("member"),
    admin: User = Depends(require_admin),
):
    _invite, token = await auth_service.create_invite(
        settings.default_instance, email, role, created_by=admin.id
    )
    return templates.TemplateResponse(
        request,
        "invite_created.html",
        {"user": admin, "email": email, "role": role, "token": token},
    )


@router.post("/admin/invites/{invite_id}/approve")
async def approve_invite_page(invite_id: str, admin: User = Depends(require_admin)):
    await auth_service.approve_invite(invite_id, settings.default_instance)
    return redirect("/admin/users")


@router.post("/admin/invites/{invite_id}/revoke")
async def revoke_invite_page(invite_id: str, admin: User = Depends(require_admin)):
    invites = await couch.db.find_docs(
        settings.couchdb_db,
        {"type": "invite", "instance_id": settings.default_instance, "_id": invite_id},
    )
    if invites:
        invites[0]["status"] = "revoked"
        await couch.db.put_doc(settings.couchdb_db, invites[0])
    return redirect("/admin/users")


@router.get("/admin/settings", response_class=HTMLResponse)
async def settings_page(
    request: Request,
    admin: User = Depends(require_admin),
):
    instance = settings.default_instance
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "instance_settings", "instance_id": instance}
    )
    settings_doc = docs[0].get("settings", {}) if docs else {}
    backups = await couch.db.find_docs(settings.couchdb_db, {"type": "backup", "instance_id": instance})
    audits = await couch.db.find_docs(settings.couchdb_db, {"type": "audit_log", "instance_id": instance})
    audits.sort(key=lambda d: d.get("created_at", ""), reverse=True)
    return templates.TemplateResponse(
        request,
        "settings.html",
        {
            "user": admin,
            "settings_json": json.dumps(settings_doc, ensure_ascii=False, indent=2),
            "backups": backups,
            "audits": audits[:50],
            "oidc_enabled": settings.oidc_enabled,
        },
    )


@router.post("/admin/settings")
async def settings_save(settings_json: str = Form(...), admin: User = Depends(require_admin)):
    try:
        parsed = json.loads(settings_json) if settings_json.strip() else {}
    except json.JSONDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON")
    instance = settings.default_instance
    docs = await couch.db.find_docs(
        settings.couchdb_db, {"type": "instance_settings", "instance_id": instance}
    )
    doc = docs[0] if docs else {
        "_id": f"instance_settings:{instance}",
        "type": "instance_settings",
        "instance_id": instance,
    }
    doc["settings"] = parsed
    await couch.db.put_doc(settings.couchdb_db, doc)
    return redirect("/admin/settings")


@router.get("/admin/export")
async def export_download(admin: User = Depends(require_admin)):
    payload = await admin_service.export_instance(settings.default_instance)
    return Response(
        content=json.dumps(payload, ensure_ascii=False, indent=2),
        media_type="application/json",
        headers={"Content-Disposition": "attachment; filename=yotei-export.json"},
    )


@router.post("/admin/import")
async def import_upload(file: UploadFile, mode: str = Form("merge"), admin: User = Depends(require_admin)):
    content = await file.read()
    payload = json.loads(content.decode())
    await admin_service.import_instance(settings.default_instance, payload, mode, admin)
    return redirect("/admin/settings")


@router.post("/admin/backups")
async def backup_create(admin: User = Depends(require_admin)):
    await admin_service.create_backup(settings.default_instance, admin)
    return redirect("/admin/settings")


@router.post("/admin/backups/{backup_id}/restore")
async def backup_restore(backup_id: str, mode: str = Form("replace"), admin: User = Depends(require_admin)):
    await admin_service.restore_backup(settings.default_instance, backup_id, mode, admin)
    return redirect("/admin/settings")


@router.get("/admin/plugins", response_class=HTMLResponse)
async def plugins_page(request: Request, admin: User = Depends(require_admin)):
    from ...core import plugins

    instance = settings.default_instance
    items = []
    for name, plugin in plugins.PLUGINS.items():
        items.append(
            {
                "name": name,
                "version": plugin.version,
                "description": plugin.description,
                "enabled": await plugins.is_enabled(instance, name),
                "settings_json": json.dumps(await plugins.get_settings(instance, name), ensure_ascii=False, indent=2),
                "hooks": sorted(plugin.hooks.keys()),
            }
        )
    return templates.TemplateResponse(request, "plugins.html", {"user": admin, "plugins": items})


@router.post("/admin/plugins/{name}/toggle")
async def plugin_toggle(name: str, enable: str = Form("true"), admin: User = Depends(require_admin)):
    from ...core import plugins

    if plugins.get_plugin(name) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plugin not found")
    await plugins.save_plugin_config(settings.default_instance, name, enable == "true", None)
    return redirect("/admin/plugins")


@router.post("/admin/plugins/{name}/settings")
async def plugin_settings_save(name: str, settings_json: str = Form(...), admin: User = Depends(require_admin)):
    from ...core import plugins

    if plugins.get_plugin(name) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plugin not found")
    try:
        parsed = json.loads(settings_json) if settings_json.strip() else {}
    except json.JSONDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON")
    await plugins.save_plugin_config(settings.default_instance, name, None, parsed)
    return redirect("/admin/plugins")


@router.get("/admin/locales", response_class=HTMLResponse)
async def locales_page(request: Request, admin: User = Depends(require_admin)):
    from ...plugins_impl.languagepacks import (
        BUILTIN_PACKS,
        _instance_overrides,
        list_custom_packs,
    )

    instance = settings.default_instance
    custom = await list_custom_packs(instance)
    all_locales = sorted(set(BUILTIN_PACKS.keys()) | set(custom.keys()))
    locales = []
    for locale in all_locales:
        overrides = await _instance_overrides(instance, locale)
        locales.append(
            {
                "locale": locale,
                "custom": locale in custom,
                "name": custom[locale].get("name", locale) if locale in custom else locale,
                "overrides_json": json.dumps(overrides, ensure_ascii=False, indent=2),
            }
        )
    return templates.TemplateResponse(
        request, "locales.html", {"user": admin, "locales": locales, "base_locale": "en"}
    )


@router.post("/admin/locales/packs")
async def locale_pack_upload(
    locale: str = Form(...),
    name: str = Form(""),
    pack_json: str = Form(...),
    admin: User = Depends(require_admin),
):
    from ...plugins_impl.languagepacks import save_custom_pack

    try:
        parsed = json.loads(pack_json) if pack_json.strip() else {}
    except json.JSONDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON")
    strings = parsed.get("strings", parsed) if isinstance(parsed, dict) else {}
    await save_custom_pack(settings.default_instance, locale, strings, name, admin.id)
    return redirect("/admin/locales")


@router.post("/admin/locales/packs/{locale}/delete")
async def locale_pack_delete(locale: str, admin: User = Depends(require_admin)):
    from ...plugins_impl.languagepacks import delete_custom_pack

    await delete_custom_pack(settings.default_instance, locale, admin.id)
    return redirect("/admin/locales")


@router.post("/admin/locales/{locale}/overrides")
async def locale_overrides_save(
    locale: str, overrides_json: str = Form(...), admin: User = Depends(require_admin)
):
    try:
        parsed = json.loads(overrides_json) if overrides_json.strip() else {}
    except json.JSONDecodeError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON")
    doc = {
        "_id": f"langpack:{settings.default_instance}:{locale}",
        "type": "langpack",
        "instance_id": settings.default_instance,
        "locale": locale,
        "overrides": parsed,
    }
    await couch.db.put_doc(settings.couchdb_db, doc)
    return redirect("/admin/locales")


@router.get("/admin/labels", response_class=HTMLResponse)
async def labels_page(request: Request, admin: User = Depends(require_admin)):
    instance = settings.default_instance
    trips = await couch.db.find_docs(settings.couchdb_db, {"type": "trip", "instance_id": instance})
    labels = sorted({label for t in trips for label in (t.get("labels") or [])})
    return templates.TemplateResponse(request, "labels.html", {"user": admin, "labels": labels})
