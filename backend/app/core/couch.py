import httpx

from .config import settings


def client() -> httpx.AsyncClient:
    return httpx.AsyncClient(
        base_url=settings.couchdb_url,
        auth=(settings.couchdb_user, settings.couchdb_password),
        timeout=30.0,
    )


async def ensure_db(name: str) -> None:
    async with client() as http:
        await http.put(f"/{name}")


async def put_doc(db: str, doc: dict) -> dict:
    doc_id = doc.pop("_id", None)
    async with client() as http:
        if doc_id:
            resp = await http.put(f"/{db}/{doc_id}", json=doc)
        else:
            resp = await http.post(f"/{db}", json=doc)
        resp.raise_for_status()
        return resp.json()


async def get_doc(db: str, doc_id: str) -> dict:
    async with client() as http:
        resp = await http.get(f"/{db}/{doc_id}")
        resp.raise_for_status()
        return resp.json()
