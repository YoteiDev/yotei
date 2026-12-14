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
        json={"title": "Essen", "location": "Trattoria", "currency": "EUR", "payer_id": payer, "status": "booked"},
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
        json={"title": "Nachberechnung", "currency": "EUR", "payer_id": admin_id, "status": "booked"},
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
        json={"title": "Essen", "currency": "EUR", "payer_id": admin_id, "status": "booked"},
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


def test_draft_not_in_summary_until_booked(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    exp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={"title": "Entwurf", "currency": "EUR", "payer_id": admin_id},
        headers=headers,
    ).json()
    assert exp["status"] == "draft"
    client.post(
        f"/v1/expenses/{exp['id']}/items",
        json={"label": "X", "amount": 500, "consumers": [{"user_id": admin_id, "share": 1.0}]},
        headers=headers,
    )
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    assert summary["totals"] == {}
    booked = client.post(f"/v1/expenses/{exp['id']}/book", headers=headers)
    assert booked.status_code == 200
    assert booked.json()["status"] == "booked"
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    assert summary["totals"] == {"EUR": 500}


def test_void_creates_traceable_counter_entry(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    _add_expense(headers, trip, payer=admin_id, amount=2000)
    expenses = client.get(f"/v1/trips/{trip['id']}/expenses", headers=headers).json()
    exp_id = expenses[0]["id"]
    resp = client.post(f"/v1/expenses/{exp_id}/void", headers=headers)
    assert resp.status_code == 200
    body = resp.json()
    all_docs = list(fake_db.docs.values())
    original = next(d for d in all_docs if d["_id"] == exp_id)
    storno = next(d for d in all_docs if d["_id"] == body["storno_id"])
    assert original["status"] == "voided"
    assert storno["reverses"] == exp_id
    storno_items = [d for d in all_docs if d.get("type") == "expense_item" and d["expense_id"] == storno["_id"]]
    assert sum(i["amount"] for i in storno_items) == -2000
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    assert summary["totals"] == {}
    audits = [d for d in all_docs if d.get("type") == "audit_log" and d["action"] == "expense.voided"]
    assert audits


def test_whole_expense_split_mode(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    exp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={
            "title": "Hotel",
            "currency": "EUR",
            "payer_id": admin_id,
            "status": "booked",
            "split_mode": "whole",
            "consumers": [{"user_id": admin_id, "share": 1.0}, {"user_id": "friend", "share": 1.0}],
        },
        headers=headers,
    ).json()
    client.post(
        f"/v1/expenses/{exp['id']}/items",
        json={"label": "Nacht 1", "amount": 1000, "consumers": [{"user_id": admin_id, "share": 1.0}]},
        headers=headers,
    )
    client.post(
        f"/v1/expenses/{exp['id']}/items",
        json={"label": "Nacht 2", "amount": 500, "consumers": [{"user_id": admin_id, "share": 1.0}]},
        headers=headers,
    )
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    balances = {b["user_id"]: b for b in summary["balances"]["EUR"]}
    assert balances[admin_id]["owed"] == 750
    assert balances["friend"]["owed"] == 750


def test_fx_conversion_in_summary(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    exp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={
            "title": "Souvenir",
            "currency": "USD",
            "payer_id": admin_id,
            "status": "booked",
            "exchange_rate": 0.9,
        },
        headers=headers,
    ).json()
    client.post(
        f"/v1/expenses/{exp['id']}/items",
        json={"label": "T-Shirt", "amount": 1000, "consumers": [{"user_id": admin_id, "share": 1.0}]},
        headers=headers,
    )
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    assert summary["totals"] == {"USD": 1000}
    assert summary["totals_default"] == {"EUR": 900}
    assert summary["default_currency"] == "EUR"


def test_category_and_labels_stored_and_filterable(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={
            "title": "Pizza",
            "currency": "EUR",
            "payer_id": admin_id,
            "status": "booked",
            "category": "restaurant",
            "labels": ["abendessen", "gruppe"],
        },
        headers=headers,
    )
    _add_expense(headers, trip, payer=admin_id, amount=2000)
    all_exp = client.get(f"/v1/trips/{trip['id']}/expenses", headers=headers).json()
    assert len(all_exp) == 2
    assert all_exp[0]["category"] == "restaurant"
    assert all_exp[0]["labels"] == ["abendessen", "gruppe"]
    filtered = client.get(
        f"/v1/trips/{trip['id']}/expenses", params={"category": "restaurant"}, headers=headers
    ).json()
    assert len(filtered) == 1 and filtered[0]["title"] == "Pizza"
    by_label = client.get(
        f"/v1/trips/{trip['id']}/expenses", params={"label": "gruppe"}, headers=headers
    ).json()
    assert len(by_label) == 1
    cats = client.get("/v1/expenses/categories", headers=headers).json()
    assert "restaurant" in cats["default"]
    assert cats["used"] == ["restaurant"]


def test_summary_groups_by_category(fake_db, monkeypatch):
    _token, headers, trip, admin_id = _setup(fake_db, monkeypatch)
    for title, category, amount in [("Pizza", "restaurant", 2000), ("Hotel", "hotel", 5000)]:
        exp = client.post(
            f"/v1/trips/{trip['id']}/expenses",
            json={"title": title, "currency": "EUR", "payer_id": admin_id, "status": "booked", "category": category},
            headers=headers,
        ).json()
        client.post(
            f"/v1/expenses/{exp['id']}/items",
            json={"label": title, "amount": amount, "consumers": [{"user_id": admin_id, "share": 1.0}]},
            headers=headers,
        )
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    assert summary["totals_by_category"] == {"restaurant": {"EUR": 2000}, "hotel": {"EUR": 5000}}
