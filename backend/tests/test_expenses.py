import asyncio

from fastapi.testclient import TestClient

from app.core.config import settings
from app.core.security import create_access_token, hash_password
from app.main import app
from app.modules.trips import service as trips_service

client = TestClient(app)
INSTANCE = {"X-Instance-ID": "default"}


def _setup(fake_db, monkeypatch):
    monkeypatch.setattr(settings, "bootstrap_token", "bootstrap-secret")
    client.post(
        "/v1/auth/bootstrap",
        json={
            "bootstrap_token": "bootstrap-secret",
            "instance_id": "default",
            "email": "admin@example.com",
            "name": "Admin",
            "password": "supersecret1",
        },
    )
    token = client.post(
        "/v1/auth/login", json={"email": "admin@example.com", "password": "supersecret1"}
    ).json()["access_token"]
    headers = {"Authorization": f"Bearer {token}", **INSTANCE}
    trip = client.post("/v1/trips", json={"title": "Rom"}, headers=headers).json()
    admin_doc = next(
        d for d in fake_db.docs.values() if d.get("type") == "user" and d.get("email") == "admin@example.com"
    )
    admin_id = admin_doc["_id"].removeprefix("user:")
    asyncio.run(trips_service.add_participant("default", trip["id"], "friend", "editor", 1.0))
    fake_db.docs["user:friend"] = {
        "_id": "user:friend",
        "type": "user",
        "email": "friend@example.com",
        "name": "Friend",
        "password_hash": hash_password("password123"),
        "status": "active",
    }
    return token, headers, trip, admin_id


def _add_expense(headers, trip, payer, amount_label="Pizza", amount=2000, consumers=None):
    consumers = consumers or [{"user_id": payer, "share": 1.0}, {"user_id": "friend", "share": 1.0}]
    exp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={"title": "Essen", "location": "Trattoria", "currency": "EUR", "payer_id": payer},
        headers=headers,
    )
    assert exp.status_code == 201, exp.text
    item = client.post(
        f"/v1/expenses/{exp.json()['id']}/items",
        json={"label": amount_label, "amount": amount, "consumers": consumers},
        headers=headers,
    )
    assert item.status_code == 201, item.text
    return exp.json(), item.json()


def test_expense_summary_balances(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    _add_expense(headers, trip, payer=admin_id, amount=2000)
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    assert summary["totals"] == {"EUR": 2000}
    balances = {b["user_id"]: b for b in summary["balances"]["EUR"]}
    assert balances[admin_id]["paid"] == 2000
    assert balances[admin_id]["owed"] == 1000
    assert balances[admin_id]["balance"] == 1000
    assert balances["friend"]["balance"] == -1000
    suggestion = summary["suggested_settlements"]["EUR"]
    assert suggestion == [{"from_user": "friend", "to_user": admin_id, "amount": 1000}]


def test_split_amount_rounding_keeps_total():
    from app.modules.expenses.service import split_amount

    consumers = [{"user_id": u, "share": 1} for u in ("a", "b", "c")]
    result = split_amount(100, consumers)
    assert sum(result.values()) == 100
    assert sorted(result.values()) == [33, 33, 34]


def test_settlement_reduces_open_debt(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    _add_expense(headers, trip, payer=admin_id, amount=2000)
    resp = client.post(
        f"/v1/trips/{trip['id']}/settlements",
        json={"from_user": "friend", "to_user": admin_id, "amount": 1000, "currency": "EUR"},
        headers=headers,
    )
    assert resp.status_code == 201
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    balances = {b["user_id"]: b for b in summary["balances"]["EUR"]}
    assert balances["friend"]["balance"] == 0
    assert balances[admin_id]["balance"] == 0
    assert summary["suggested_settlements"]["EUR"] == []


def test_expense_allowed_in_history_phase(fake_db, monkeypatch):
    token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    client.post(f"/v1/trips/{trip['id']}/phase", json={"phase": "history"}, headers=headers)
    exp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={"title": "Nachberechnung", "currency": "EUR", "payer_id": admin_id},
        headers=headers,
    )
    assert exp.status_code == 201


def test_expense_forbidden_for_outsider(fake_db, monkeypatch):
    _token, _headers, trip, _admin_id = _setup(fake_db, monkeypatch)
    fake_db.docs["user:outsider"] = {
        "_id": "user:outsider",
        "type": "user",
        "email": "outsider@example.com",
        "name": "Outsider",
        "password_hash": hash_password("password123"),
        "status": "active",
    }
    fake_db.docs["membership:default:outsider"] = {
        "_id": "membership:default:outsider",
        "type": "membership",
        "instance_id": "default",
        "user_id": "outsider",
        "role": "member",
    }
    headers = {"Authorization": f"Bearer {create_access_token('outsider')}", **INSTANCE}
    resp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={"title": "X", "currency": "EUR", "payer_id": "outsider"},
        headers=headers,
    )
    assert resp.status_code == 403


def test_item_consumer_must_be_participant(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    exp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={"title": "Essen", "currency": "EUR", "payer_id": admin_id},
        headers=headers,
    ).json()
    resp = client.post(
        f"/v1/expenses/{exp['id']}/items",
        json={"label": "Pizza", "amount": 100, "consumers": [{"user_id": "ghost", "share": 1.0}]},
        headers=headers,
    )
    assert resp.status_code == 400


def test_ledger_is_append_only(fake_db, monkeypatch):
    paths = client.get("/openapi.json").json()["paths"]
    expense_paths = [p for p in paths if "expense" in p]
    for path in expense_paths:
        methods = paths[path].keys()
        assert "patch" not in methods and "delete" not in methods, f"append-only violated: {path}"


def test_receipt_upload(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    exp, _item = _add_expense(headers, trip, payer=admin_id)
    resp = client.post(
        f"/v1/expenses/{exp['id']}/receipt",
        files={"file": ("kassenbon.jpg", b"fake-image-bytes", "image/jpeg")},
        headers=headers,
    )
    assert resp.status_code == 201
    assert (exp["id"], "kassenbon.jpg") in fake_db.attachments
