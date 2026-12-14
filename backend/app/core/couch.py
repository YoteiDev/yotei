import httpx

from .config import settings


class CouchDB:
    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(
            base_url=settings.couchdb_url,
            auth=(settings.couchdb_user, settings.couchdb_password),
            timeout=30.0,
        )

    async def ensure_db(self, name: str) -> None:
        async with self.client() as http:
            await http.put(f"/{name}")

    async def put_doc(self, db: str, doc: dict) -> dict:
        doc_id = doc.pop("_id", None)
        async with self.client() as http:
            if doc_id:
                resp = await http.put(f"/{db}/{doc_id}", json=doc)
            else:
                resp = await http.post(f"/{db}", json=doc)
            resp.raise_for_status()
            return resp.json()

    async def get_doc(self, db: str, doc_id: str) -> dict:
        async with self.client() as http:
            resp = await http.get(f"/{db}/{doc_id}")
            resp.raise_for_status()
            return resp.json()

    async def find_docs(self, db: str, selector: dict) -> list[dict]:
        async with self.client() as http:
            resp = await http.post(f"/{db}/_find", json={"selector": selector, "limit": 1000})
            resp.raise_for_status()
            return resp.json().get("docs", [])

    async def put_attachment(self, db: str, doc_id: str, name: str, content: bytes, content_type: str) -> dict:
        doc = await self.get_doc(db, doc_id)
        async with self.client() as http:
            resp = await http.put(
                f"/{db}/{doc_id}/{name}?rev={doc['_rev']}",
                content=content,
                headers={"Content-Type": content_type},
            )
            resp.raise_for_status()
            return resp.json()

    async def delete_doc(self, db: str, doc_id: str) -> dict:
        doc = await self.get_doc(db, doc_id)
        async with self.client() as http:
            resp = await http.delete(f"/{db}/{doc_id}?rev={doc['_rev']}")
            resp.raise_for_status()
            return resp.json()


db = CouchDB()
