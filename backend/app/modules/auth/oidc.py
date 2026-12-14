import secrets
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import HTTPException, status

from ...core.config import settings

_discovery_cache: dict | None = None


def _check_enabled() -> None:
    if not settings.oidc_enabled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OIDC is not enabled")


async def _discovery() -> dict:
    global _discovery_cache
    if _discovery_cache is None:
        issuer = settings.oidc_issuer_url.rstrip("/")
        async with httpx.AsyncClient(timeout=15.0) as http:
            resp = await http.get(f"{issuer}/.well-known/openid-configuration")
        if resp.status_code != 200:
            raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="OIDC discovery failed")
        _discovery_cache = resp.json()
    return _discovery_cache


async def authorize_url() -> str:
    _check_enabled()
    discovery = await _discovery()
    params = {
        "client_id": settings.oidc_client_id,
        "redirect_uri": settings.oidc_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": secrets.token_urlsafe(16),
    }
    return f"{discovery['authorization_endpoint']}?{urlencode(params)}"


async def exchange_code(code: str) -> dict:
    _check_enabled()
    discovery = await _discovery()
    async with httpx.AsyncClient(timeout=15.0) as http:
        token_resp = await http.post(
            discovery["token_endpoint"],
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": settings.oidc_redirect_uri,
                "client_id": settings.oidc_client_id,
                "client_secret": settings.oidc_client_secret,
            },
        )
        if token_resp.status_code != 200:
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="OIDC token exchange failed")
        id_token = token_resp.json()["id_token"]
        jwks = (await http.get(discovery["jwks_uri"])).json()
    signing_keys = [k for k in jwks["keys"] if k.get("use", "sig") == "sig"]
    key = jwt.PyJWK.from_dict(signing_keys[0], algorithm="RS256")
    payload = jwt.decode(
        id_token,
        key.key,
        algorithms=["RS256"],
        audience=settings.oidc_client_id,
        issuer=discovery["issuer"],
    )
    return payload
