"""Return reconciliation through the two stores' scoped manager endpoints."""
import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api import store_returns
from app.db.session import Base
from app.models import Store
from app.models.manager_purchase import ManagerPurchaseRequest
from app.models.store_inventory import StoreStockEvent, StoreStockRule, StoreTrafficDay
from app.models.store_return import StoreReturnEvent
from app.services.store_inventory import inventory_view
from app.services.store_receiving import business_day
from scripts import manager_stock_daily
from test_member_followups import env, header


CODES = {1: "hxy-anyang-ziwei-001", 2: "hxy-anyang-huafu-002"}
SKU = "TEST-TEA"


def ident():
    return str(uuid4())


@pytest.fixture
def workflow(env, monkeypatch):
    client, sessions, _ = env
    client.app.include_router(store_returns.router, prefix="/api/v1")
    clock = datetime.now(UTC) - timedelta(hours=3)
    shelves, purchases = {}, {}
    with sessions.begin() as db:
        models = [ManagerPurchaseRequest, StoreStockRule, StoreStockEvent, StoreTrafficDay, StoreReturnEvent]
        Base.metadata.create_all(db.get_bind(), tables=[m.__table__ for m in models])
        for shop, code in CODES.items():
            day = business_day(code, clock)
            db.get(Store, shop).store_code = code
            purchase = purchases[shop] = ident()
            order = f"TEST-ORDER-{shop}"
            at = clock.isoformat()
            shelves[shop] = dict(as_of=at, available=True, stale=False, orders=[], warehouse_returns=[],
                                 products=[dict(name=SKU, code=SKU, unit="盒")])
            db.add(ManagerPurchaseRequest(request_id=purchase, store_id=shop, staff_id=shop, status="ordered",
                   items=[dict(code=SKU, qty=6)], quote={"lines":[dict(code=SKU, qty=6, unit="盒")]},
                   receipt=dict(order_no=order, source_status="COMPLETED", source_updated_at=at),
                   created_at=clock, updated_at=clock))
            db.add(StoreStockRule(request_id=ident(), request_hash="test", store_id=shop, staff_id=shop,
                   sku=SKU, effective_on=day - timedelta(days=10), revision=1, area="仓库", basis="manual",
                   stock_unit="包", purchase_unit="盒", pack_size=20, per_guest=0, safety=5, target=15, created_at=clock))
            db.add(StoreStockEvent(request_id=ident(), request_hash="test", store_id=shop, staff_id=shop,
                   sku=SKU, kind="count", quantity=90, stock_unit="包", business_day=day-timedelta(days=1),
                   note="", created_at=clock-timedelta(days=1)))
            db.add(StoreStockEvent(request_id=ident(), request_hash="test", store_id=shop, staff_id=shop,
                   sku=SKU, kind="receipt", quantity=60, received_packs=6, expected_packs=6, stock_unit="包",
                   business_day=day, source_order=order, source_purchase=purchase, source_shipment="SHIP",
                   receipt_request_id=ident(), source_received_at=clock, source_unit="盒", note="", created_at=clock))
    get_shelf = lambda store: shelves[store.id]
    monkeypatch.setattr(store_returns, "shelf_for_store", get_shelf)
    monkeypatch.setattr(manager_stock_daily, "shelf_for_store", get_shelf)

    def path(shop):
        return f"/api/v1/admin/v2/manager/supply/purchases/{purchases[shop]}/returns"

    def get(shop=1):
        response = client.get(path(shop), headers=header(shop))
        assert response.status_code == 200, response.text
        return response.json()

    def post(shop=1, key=None, packs="1", **options):
        body = dict(store_id=shop, request_id=key or ident(), shipment_id="SHIP", code=SKU, unit="盒", packs=packs)
        return client.post(path(shop), headers=header(shop), json={**body, **options})

    def stock(shop=1):
        with sessions() as db:
            return inventory_view(db, shop, shelves[shop], business_day(CODES[shop], datetime.now(UTC)))["rows"][0]

    def rows():
        with sessions() as db:
            return db.scalar(select(func.count()).select_from(StoreReturnEvent))

    def doc(shop=1, key="DOC-1", packs="1", **overrides):
        return dict(id=key, number="TH-"+key, order=f"TEST-ORDER-{shop}", shipment="SHIP",
                    recorded_at=(clock + timedelta(hours=1)).isoformat(),
                    lines=[dict(code=SKU, unit="盒", packs=packs)]) | overrides

    return SimpleNamespace(client=client, sessions=sessions, shelves=shelves, purchases=purchases, clock=clock,
                           path=path, get=get, post=post, stock=stock, rows=rows, doc=doc)


def test_old_conversion_warehouse_first_and_later_physical_handoff(workflow):
    w = workflow
    w.shelves[1]["warehouse_returns"].append(w.doc(packs="2.5"))
    assert w.get()["shipments"][0]["lines"][0]["warehouse_packs"] == "2.5"
    assert w.stock()["estimate"] == 125
    assert w.rows() == 0
    manager_stock_daily.run_store(w.sessions, 1)
    assert w.rows() == 0
    manager_stock_daily.run_store(w.sessions, 1, recover=True)
    assert w.rows() == 1
    key = ident()
    assert w.post(key=key, packs="0.5").json()["state"] == "recorded"
    assert w.stock()["estimate"] == 120
    assert w.stock(2)["estimate"] == 150
    assert w.rows() == 2
    assert w.client.get(w.path(1), headers=header(2)).status_code == 404
    assert w.client.get(w.path(2), headers=header(21)).status_code == 403
    assert w.client.get(w.path(1)).status_code in (401,403)
    assert w.post(2, key=key).status_code == 409
    w.shelves[1].update(warehouse_returns=None)
    assert not w.get()["source_ready"]
    assert w.post(key=ident()).status_code == 503
    assert w.post(key=key, packs="0.50").json()["state"] == "already_recorded"
    assert w.rows() == 2


@pytest.mark.parametrize("change", ["missing", "quantity", "unit", "shipment", "early", "excess"])
def test_source_discrepancy_stops_only_the_affected_store(workflow, change):
    w = workflow
    docs = w.shelves[1]["warehouse_returns"]
    docs.append(w.doc())
    manager_stock_daily.run_store(w.sessions, 1, recover=True)
    if change == "missing":
        docs.clear()
    elif change == "quantity":
        docs[0]["lines"][0]["packs"] = "2"
    elif change == "unit":
        docs[0]["lines"][0]["unit"] = "箱"
    elif change == "shipment":
        docs[0]["shipment"] = "UNRECEIVED"
    elif change == "early":
        docs.append(w.doc(key="EARLY", recorded_at=(w.clock-timedelta(days=1)).isoformat()))
    else:
        docs.append(w.doc(key="TOO-MUCH", packs="6"))
    assert w.stock()["state"] == "return_check"
    assert w.stock()["recommended_packs"] is None
    assert w.get()["shipments"][0]["lines"][0]["blocked_reason"]
    assert w.post().status_code == 409
    assert w.stock(2)["estimate"] == 150
    manager_stock_daily.run_store(w.sessions, 1, recover=True)
    assert w.rows() == 1


def test_count_between_possible_outbound_and_warehouse_receipt(workflow):
    w = workflow
    def recount(at, quantity):
        with w.sessions.begin() as db:
            db.add(StoreStockEvent(request_id=ident(), request_hash="test", store_id=1, staff_id=1, sku=SKU,
                   kind="count", quantity=quantity, stock_unit="包", business_day=business_day(CODES[1], at),
                   note="", created_at=at))
    recount(w.clock + timedelta(minutes=10), 145)
    w.shelves[1]["warehouse_returns"].append(w.doc(packs="2"))
    assert w.stock()["state"] == "return_check"
    assert w.stock()["estimate"] is None
    recount(w.clock + timedelta(hours=2), 130)
    assert w.stock()["estimate"] == 130
    assert w.stock()["returned"] == 0


@pytest.mark.skipif(not os.getenv("FOLLOWUP_TEST_DATABASE_URL"), reason="Requires disposable PostgreSQL row locks")
def test_parallel_handoffs_hold_the_store_limit(workflow):
    w = workflow
    keys = [ident(), ident()]
    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(lambda k: w.post(key=k, packs="4").status_code, keys))
    assert sorted(statuses) == [200, 409]
    key = ident()
    with ThreadPoolExecutor(max_workers=2) as pool:
        states = list(pool.map(lambda _: w.post(key=key, packs="2").json()["state"], keys))
    assert sorted(states) == ["already_recorded", "recorded"]
    assert w.rows() == 2 and w.stock()["estimate"] == 90

def test_foreign_order_and_partly_unmatched_warehouse_document(workflow):
    w = workflow
    docs = w.shelves[1]["warehouse_returns"]
    docs.append(w.doc(shop=2))
    assert w.get()["unmatched"] == []
    assert w.stock()["estimate"] == 150
    doc = w.doc()
    doc["lines"].append(dict(code="OTHER-SKU", unit="盒", packs="1"))
    docs.append(doc)
    report = w.get()
    assert [u["code"] for u in report["unmatched"]] == ["OTHER-SKU"]
    assert report["shipments"][0]["lines"][0]["warehouse_packs"] == "0"
    assert w.stock()["state"] == "return_check"
    manager_stock_daily.run_store(w.sessions, 1, recover=True)
    assert w.rows() == 0
