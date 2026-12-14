import secrets
from urllib.parse import urlencode

import httpx
import jwt
from fastapi import HTTPException, status

from ...core.config import settings


def authorize_url() -> str:
    if not settings.oidc_enabled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OIDC is not enabled")
    params = {
        "client_id": settings.oidc_client_id,
        "redirect_uri": settings.oidc_redirect_uri,
        "response_type": "code",
        "scope": "openid email profile",
        "state": secrets.token_urlsafe(16),
    }
    return f"{settings.oidc_issuer_url.rstrip('/')}/protocol/openid-connect/auth?{urlencode(params)}"


async def exchange_code(code: str) -> dict:
    if not settings.oidc_enabled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OIDC is not enabled")
    issuer = settings.oidc_issuer_url.rstrip("/")
    async with httpx.AsyncClient(timeout=15.0) as http:
        token_resp = await http.post(
            f"{issuer}/protocol/openid-connect/token",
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
        jwks = (await http.get(f"{issuer}/protocol/openid-connect/certs")).json()
    signing_keys = [k for k in jwks["keys"] if k.get("use", "sig") == "sig"]
    key = jwt.PyJWK.from_dict(signing_keys[0], algorithm="RS256")
    payload = jwt.decode(
        id_token,
        key.key,
        algorithms=["RS256"],
        audience=settings.oidc_client_id,
        issuer=f"{issuer}/protocol/openid-connect",
    )
    return payload
