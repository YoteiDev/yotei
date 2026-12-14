import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, status

from ...core import couch
from ...core.auth import User, get_current_user
from ...core.config import settings

router = APIRouter(prefix="/v1/sync", tags=["sync"])


async def allowed_instances(user: User) -> set[str]:
    return set(user.roles.keys())


async def proxy(request: Request, path: str, user: User) -> httpx.Response:
    body = await request.body()
    params = dict(request.query_params)
    async with couch.db.client() as http:
        return await http.request(
            request.method,
            f"/{settings.couchdb_db}/{path}",
            params=params,
            content=body if body else None,
            headers={"Content-Type": "application/json"},
        )


@router.get("/changes")
async def changes(request: Request, user: User = Depends(get_current_user)):
    instances = await allowed_instances(user)
    resp = await proxy(request, "_changes?include_docs=true", user)
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    data = resp.json()
    data["results"] = [
        r for r in data.get("results", []) if r.get("doc", {}).get("instance_id") in instances
    ]
    return data


@router.post("/_bulk_docs")
async def bulk_docs(request: Request, user: User = Depends(get_current_user)):
    instances = await allowed_instances(user)
    payload = await request.json()
    for doc in payload.get("docs", []):
        doc_instance = doc.get("instance_id")
        if doc_instance and doc_instance not in instances:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"No access to instance {doc_instance}",
            )
    resp = await proxy(request, "_bulk_docs", user)
    if resp.status_code not in (200, 201):
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    return resp.json()


@router.post("/_bulk_get")
async def bulk_get(request: Request, user: User = Depends(get_current_user)):
    instances = await allowed_instances(user)
    resp = await proxy(request, "_bulk_get", user)
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    data = resp.json()
    filtered = []
    for result in data.get("results", []):
        kept = [
            d
            for d in result.get("docs", [])
            if d.get("ok", {}).get("instance_id") in instances
        ]
        if kept:
            result["docs"] = kept
            filtered.append(result)
    data["results"] = filtered
    return data


@router.post("/_revs_diff")
async def revs_diff(request: Request, user: User = Depends(get_current_user)):
    resp = await proxy(request, "_revs_diff", user)
    if resp.status_code != 200:
        raise HTTPException(status_code=resp.status_code, detail=resp.text)
    return resp.json()
