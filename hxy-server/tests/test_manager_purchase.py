from datetime import datetime, timezone
from uuid import uuid4

import pytest

from app.api.manager_purchase import router
from app.models import Staff, StaffScopeAssignment, Store
from app.models.manager_purchase import ManagerPurchaseRequest
from app.models.store_inventory import StoreStockEvent
from app.services import manager_purchase as supply
from app.services.manager_supply_snapshot import STORE_MAP
from test_member_followups import env, header


BASE = "/api/v1/admin/v2/manager/supply/purchases"
QUOTE_ID = "5" * 64


@pytest.fixture
def setup_purchase(env, tmp_path, monkeypatch):
    client, sessions, _ = env
    client.app.include_router(router, prefix="/api/v1")
    with sessions.begin() as db:
        ManagerPurchaseRequest.__table__.create(db.connection())
        StoreStockEvent.__table__.create(db.connection())
        for store_id, code in enumerate(STORE_MAP, 1):
            db.get(Store, store_id).store_code = code
    monkeypatch.setattr(supply, "CREDENTIALS", tmp_path / "absent.json")
    monkeypatch.setattr(supply, "CHECKOUT_SOCKET", tmp_path / "absent.sock")
    return client


def test_store_scope_and_unconfigured_cart(setup_purchase):
    client = setup_purchase
    key = str(uuid4())
    cart = {"request_id": key, "store_id": 1, "items": [{"code": "QA", "qty": 2}]}
    assert client.post(BASE + "/preview", json=cart).status_code == 401
    assert client.post(BASE + "/preview", headers=header(11), json=cart).status_code == 403
    assert client.post(BASE + "/preview", headers=header(2), json=cart).status_code == 403
    reply = client.post(BASE + "/preview", headers=header(1), json=cart).json()
    assert reply["status"] == "draft" and reply["quote"] is None and "尚未下单" in reply["message"]
    assert client.get(BASE + "/" + key, headers=header(2)).status_code == 404
    assert client.get(BASE + "/" + key + "?store_id=1", headers=header(1)).status_code == 422
    assert client.post(BASE + "/preview", headers=header(1), json={**cart, "items": [{"code": "QA", "qty": 2.25}]}).status_code == 409
    assert client.post(BASE + "/preview", headers=header(1), json={**cart, "items": [{"code": "QA", "qty": 0.001}]}).status_code == 422
    assert client.post(BASE + "/" + key + "/confirm", headers=header(1),
                       json={"store_id": 1, "quote_id": QUOTE_ID, "confirmed": True}).status_code == 409


def test_lost_confirm_receipt_recovers_and_tracks_same_order(setup_purchase, env, monkeypatch):
    client = setup_purchase
    key = str(uuid4())
    quote = {"id": QUOTE_ID, "total_milli": 5401, "warnings": [],
             "lines": [{"code": "QA", "name": "合成香皂", "unit": "盒", "qty": 1.25,
                        "unit_price_milli": 4321, "amount_milli": 5401}]}
    with env[1].begin() as db:
        db.add(Staff(id=4, store_id=1, username="other-manager", name="同店店长", password_hash="unused", role="manager"))
        db.flush()
        db.add(StaffScopeAssignment(id=4, staff_id=4, scope_type="store", scope_id=1, role="store_manager", status="active"))
    status = "PENDING"
    actions = []

    def exchange(store, request_id, action, **payload):
        assert store == "hxy-anyang-ziwei-001" and request_id == key
        actions.append(action)
        if action == "preview":
            return {"state": "quoted", "quote": quote}
        if action == "confirm":
            raise supply.Unavailable
        return {"state": "ordered", "quote_id": QUOTE_ID, "order_no": "HXY20261204-9182", "source_status": status,
                "total_milli": 5401, "source_updated_at": datetime.now(timezone.utc).isoformat(), "shipments": []}

    monkeypatch.setattr(supply, "exchange", exchange)
    monkeypatch.setattr(supply, "connection", lambda code: ())
    cart = {"request_id": key, "store_id": 1, "items": [{"code": "QA", "qty": 1.25}]}
    assert client.post(BASE + "/preview", headers=header(1), json=cart).json()["status"] == "quoted"
    confirm = BASE + "/" + key + "/confirm"
    confirmed = {"store_id": 1, "confirmed": True, "quote_id": QUOTE_ID}
    for value in (False, 1, "true"):
        assert client.post(confirm, headers=header(1), json={**confirmed, "confirmed": value}).status_code == 422
    assert client.get(BASE + "/" + key, headers=header(4)).status_code == 404
    assert client.post(confirm, headers=header(1), json={**confirmed, "quote_id": "6" * 64}).status_code == 409
    assert client.post(confirm, headers=header(2), json=confirmed).status_code == 403
    assert client.post(confirm, headers=header(1), json=confirmed).json()["status"] == "pending"
    assert client.get(BASE + "/current", headers=header(1)).json()["purchase"]["request_id"] == key
    assert client.get(BASE + "/current", headers=header(2)).json()["purchase"] is None
    same = client.get(BASE + "/" + key, headers=header(1)).json()
    assert same["status"] == "ordered" and same["receipt"]["order_no"] == "HXY20261204-9182"
    status = "RECEIVED"
    latest = client.get(BASE + "/" + key, headers=header(1)).json()
    assert latest["receipt"]["source_status"] == "RECEIVED"
    assert client.post(confirm, headers=header(1), json=confirmed).json()["receipt"] == latest["receipt"]
    assert client.get(BASE + "/orders", headers=header(4)).json()["orders"][0]["request_id"] == key
    shared = client.get(BASE + "/orders/HXY20261204-9182", headers=header(4)).json()["purchase"]
    assert shared["receipt"]["order_no"] == same["receipt"]["order_no"] and shared["local_receiving"] == {}
    assert client.get(BASE + "/orders/HXY20261204-9182", headers=header(2)).json()["purchase"] is None
    assert actions == ["preview", "confirm", "lookup", "lookup", "lookup"]


def test_foreign_or_invalid_upstream_receipt_never_confirms():
    with pytest.raises(supply.Unavailable):
        supply._read_result(200, {"store_code": "KH-002", "request_id": "same"}, "lookup", "KH-001", "same")
    with pytest.raises(supply.Unavailable):
        supply.read_receipt({"state": "ordered", "order_no": "fake", "quote_id": QUOTE_ID,
                             "total_milli": 10}, {"id": QUOTE_ID, "total_milli": 10})
