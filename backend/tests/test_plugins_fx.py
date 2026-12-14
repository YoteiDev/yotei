import asyncio

from fastapi.testclient import TestClient

from app.core import plugins
from app.core.config import settings
from app.main import app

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
    return {"Authorization": f"Bearer {token}", **INSTANCE}


def _set_manual_rates(fake_db, rates):
    fake_db.docs["plugin_settings:default:fx"] = {
        "_id": "plugin_settings:default:fx",
        "type": "plugin_settings",
        "instance_id": "default",
        "plugin": "fx",
        "enabled": True,
        "settings": {"provider": "manual", "base_currency": "EUR", "rates": rates},
    }


def test_plugin_registry_and_admin_api(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    assert "fx" in plugins.PLUGINS
    listed = client.get("/v1/plugins", headers=headers).json()
    fx = next(p for p in listed if p["name"] == "fx")
    assert fx["enabled"] is True
    assert "fx_rate" in fx["hooks"]

    updated = client.put(
        "/v1/plugins/fx/settings", json={"settings": {"provider": "manual", "rates": {"USD": 0.9}}}, headers=headers
    )
    assert updated.status_code == 200
    disabled = client.post("/v1/plugins/fx/disable", headers=headers)
    assert disabled.json()["enabled"] is False
    enabled = client.post("/v1/plugins/fx/enable", headers=headers)
    assert enabled.json()["enabled"] is True


def test_fx_manual_rates_and_convert(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _set_manual_rates(fake_db, {"USD": 0.9, "CHF": 1.05})
    rates = client.get("/v1/fx/rates", headers=headers).json()
    assert rates["base"] == "EUR"
    assert rates["rates"]["USD"] == 0.9

    conv = client.get("/v1/fx/convert", params={"amount": 1000, "from_currency": "USD", "to": "EUR"}, headers=headers)
    assert conv.status_code == 200
    assert conv.json()["result"] == 1111

    hook = asyncio.run(plugins.call_hook("fx_rate", "USD", "EUR", instance_id="default"))
    assert round(hook, 4) == round(1 / 0.9, 4)


def test_fx_disabled_hook_returns_none(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _set_manual_rates(fake_db, {"USD": 0.9})
    client.post("/v1/plugins/fx/disable", headers=headers)
    hook = asyncio.run(plugins.call_hook("fx_rate", "USD", "EUR", instance_id="default"))
    assert hook is None


def test_expense_summary_uses_fx_hook(fake_db, monkeypatch):
    headers = _setup(fake_db, monkeypatch)
    _set_manual_rates(fake_db, {"USD": 0.9})
    trip = client.post("/v1/trips", json={"title": "NY"}, headers=headers).json()
    admin_id = next(
        d["_id"].removeprefix("user:") for d in fake_db.docs.values() if d.get("email") == "admin@example.com"
    )
    exp = client.post(
        f"/v1/trips/{trip['id']}/expenses",
        json={"title": "Museum", "currency": "USD", "payer_id": admin_id, "status": "booked"},
        headers=headers,
    ).json()
    client.post(
        f"/v1/expenses/{exp['id']}/items",
        json={"label": "Ticket", "amount": 2000, "consumers": [{"user_id": admin_id, "share": 1.0}]},
        headers=headers,
    )
    summary = client.get(f"/v1/trips/{trip['id']}/expenses/summary", headers=headers).json()
    assert summary["totals"] == {"USD": 2000}
    assert summary["totals_default"] == {"EUR": 2222}
