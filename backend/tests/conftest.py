import pytest

from app.core import couch


class FakeDB:
    def __init__(self):
        self.docs: dict[str, dict] = {}

    async def ensure_db(self, name: str) -> None:
        return None

    async def put_doc(self, db: str, doc: dict) -> dict:
        self.docs[doc["_id"]] = dict(doc)
        return {"ok": True, "id": doc["_id"], "rev": "1-fake"}

    async def get_doc(self, db: str, doc_id: str) -> dict:
        if doc_id not in self.docs:
            raise LookupError(doc_id)
        return self.docs[doc_id]

    async def find_docs(self, db: str, selector: dict) -> list[dict]:
        return [d for d in self.docs.values() if all(d.get(k) == v for k, v in selector.items())]

    async def delete_doc(self, db: str, doc_id: str) -> dict:
        self.docs.pop(doc_id, None)
        return {"ok": True}


@pytest.fixture
def fake_db(monkeypatch):
    fake = FakeDB()
    monkeypatch.setattr(couch.db, "ensure_db", fake.ensure_db)
    monkeypatch.setattr(couch.db, "put_doc", fake.put_doc)
    monkeypatch.setattr(couch.db, "get_doc", fake.get_doc)
    monkeypatch.setattr(couch.db, "find_docs", fake.find_docs)
    monkeypatch.setattr(couch.db, "delete_doc", fake.delete_doc)
    return fake
