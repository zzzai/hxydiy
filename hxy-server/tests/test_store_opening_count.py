"""Opening counts are physical observations owned by one store and counting unit."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import os
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api import store_inventory as api
from app.db.session import Base
from app.models import Store
from app.models.manager_purchase import ManagerPurchaseRequest
from app.models.store_inventory import StoreStockEvent, StoreStockRule, StoreTrafficDay
from app.models.store_return import StoreReturnEvent
from app.services.manager_supply_snapshot import STORE_MAP
from test_member_followups import env, header


PATH = "/api/v1/admin/v2/manager/supply/inventory"
DAY = date(2026, 12, 5)
SKU = "QA-OPENING"


@pytest.fixture
def opening(env, monkeypatch):
    client, sessions, _ = env
    client.app.include_router(api.router, prefix="/api/v1")
    with sessions.begin() as db:
        models = (ManagerPurchaseRequest, StoreStockRule, StoreStockEvent, StoreTrafficDay, StoreReturnEvent)
        Base.metadata.create_all(db.get_bind(), tables=[m.__table__ for m in models])
        for shop, code in enumerate(STORE_MAP, 1):
            db.get(Store, shop).store_code = code
    product = dict(code=SKU, name="合成护理品", category="销售品", unit="箱", spec="", image=None)
    shelf = dict(available=True, stale=False, products=[product], orders=[], warehouse_returns=[], as_of=None)
    monkeypatch.setattr(api, "shelf_for_store", lambda store: shelf)
    monkeypatch.setattr(api, "_today", lambda store: DAY)
    return client, sessions, shelf


def count(shop, quantity, **changes):
    return dict(store_id=shop, request_id=str(uuid4()), sku=SKU, kind="count", day=DAY.isoformat(),
                stock_unit="瓶", quantity=quantity) | changes


def rule(shop, **changes):
    return dict(store_id=shop, request_id=str(uuid4()), sku=SKU, basis="manual", area="前台",
                stock_unit="瓶", purchase_unit="箱", pack_size="6", per_guest="0", safety="1", target="12") | changes


def save(client, path, body, who=1):
    return client.post(PATH + "/" + path, headers=header(who), json=body)


def row(client, who=1):
    response = client.get(PATH, headers=header(who))
    assert response.status_code == 200, response.text
    return response.json()["rows"][0]


@pytest.mark.parametrize("shop,quantity", [(1, "0"), (2, "1.2501")])
def test_count_before_rule_preserves_fact_and_does_not_start_estimation(opening, shop, quantity):
    client, sessions, _ = opening
    other = 3 - shop
    entry = count(shop, quantity)
    assert save(client, "events", entry, other).status_code == 403
    assert save(client, "events", entry, 11).status_code == 403
    response = save(client, "events", entry, shop)
    assert response.status_code == 200, response.text
    assert save(client, "events", entry, shop).json()["request_id"] == entry["request_id"]
    seen = row(client, shop)
    assert seen["count_id"] == entry["request_id"] and seen["counted_unit"] == "瓶"
    assert float(seen["counted"]) == float(quantity) and seen["counted_on"] == DAY.isoformat()
    assert seen["rule"] is None and seen["estimate"] is None and seen["recommended_packs"] is None
    assert row(client, other)["count_id"] is None
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(StoreStockRule)) == 0
        assert db.scalar(select(func.count()).select_from(StoreStockEvent)) == 1
    assert save(client, "events", {**entry, "quantity": "9"}, shop).status_code == 409
    assert save(client, "events", count(shop, "9"), shop).status_code == 409
    assert save(client, "rules", rule(shop, stock_unit="箱"), shop).status_code == 409
    assert save(client, "rules", rule(shop), shop).status_code == 200
    assert float(row(client, shop)["estimate"]) == float(quantity)


def test_no_rule_gates_catalog_and_allows_explicit_recount_in_a_new_unit(opening):
    client, _, shelf = opening
    for changes, expected in [({"sku": "OTHER"}, 422), ({"stock_unit": " "}, 422),
                              ({"stock_unit": "x"*33}, 422), ({"quantity": ""}, 422),
                              ({"kind": "issue", "note": "实际领用"}, 409)]:
        assert save(client, "events", count(1, **({"quantity": "1"} | changes))).status_code == expected
    shelf["stale"] = True
    assert save(client, "events", count(1, "1")).status_code == 409
    shelf["stale"] = False
    first = count(1, "2", stock_unit="箱")
    assert save(client, "events", first).status_code == 200
    second = count(1, "11.5", previous_count_id=first["request_id"])
    assert save(client, "events", second).status_code == 200
    assert row(client)["counted_unit"] == "瓶"
    assert save(client, "rules", rule(1)).status_code == 200
    assert float(row(client)["estimate"]) == 11.5


def test_rule_gap_requires_a_new_count_before_advice(opening):
    client, _, _ = opening
    old = count(1, "21", day=(DAY - timedelta(days=4)).isoformat())
    assert save(client, "events", old).status_code == 200
    assert save(client, "rules", rule(1)).status_code == 200
    blocked = row(client)
    assert blocked["state"] == "rule_gap" and blocked["estimate"] is None and blocked["recommended_packs"] is None
    assert blocked["count_id"] == old["request_id"]
    new = count(1, "10", previous_count_id=old["request_id"])
    assert save(client, "events", new).status_code == 200
    assert float(row(client)["estimate"]) == 10


@pytest.mark.skipif(not os.getenv("FOLLOWUP_TEST_DATABASE_URL"), reason="Requires PostgreSQL row locking")
def test_two_opening_counts_cannot_replace_one_another(opening):
    client, sessions, _ = opening
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda n: save(client, "events", count(1, n)), ["2", "3"]))
    assert sorted(r.status_code for r in responses) == [200, 409]
    with sessions() as db:
        assert db.scalar(select(func.count()).select_from(StoreStockEvent)) == 1
