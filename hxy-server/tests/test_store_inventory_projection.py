from datetime import UTC, date, datetime, timedelta
from decimal import Decimal as D
from types import SimpleNamespace as Row

from app.services.store_inventory import ClosedTraffic, project_item
from app.services.store_receiving import business_day

TODAY = date(2026, 12, 4)
BASE = TODAY - timedelta(days=2)
PRODUCT = dict(code="QA-ROLL", unit="包")


def rule(when=BASE, rate="2", basis="guest"):
    return Row(request_id="rule", effective_on=when, revision=1, basis=basis, area="足疗区",
               stock_unit="张", purchase_unit="包", pack_size=D("20"), per_guest=D(rate), safety=D("50"), target=D("130"))


def count():
    return Row(request_id="count", sku=PRODUCT["code"], business_day=BASE, kind="count", quantity=D("100"),
               stock_unit="张", source_received_at=None, created_at=datetime(2026, 12, 2, 14, tzinfo=UTC))


def project(traffic, orders=(), rules=None, events=None, stale=False):
    return project_item(PRODUCT, [rule()] if rules is None else rules, [count()] if events is None else events,
                        ClosedTraffic([Row(business_day=day, guests=n) for day,n in traffic]),
                        list(orders), TODAY, stale)


def test_restock_counts_current_packaging_order_separately_from_physical_balance():
    order = dict(number="qa1", status="PARTIALLY_SHIPPED", lines=[
        dict(code=PRODUCT["code"], unit="包", ordered=3, shipped=2)])
    result = project([(BASE + timedelta(days=1),30)], [order])
    assert (result["estimate"], result["in_transit_packs"], result["ordered_packs"]) == (40,2,1)
    assert result["recommended_packs"] == 2
    assert result["state"] == "low"
    assert project([(BASE+timedelta(days=1),30)], [order], stale=True)["state"] == "check_supply"


def test_no_guest_source_missing_day_and_zero_guest_are_distinct():
    assert project([])["state"] == "missing_days"
    assert project([])["estimate"] is None
    assert project([(BASE+timedelta(days=1),0)])["estimate"] == 100
    assert project([],rules=[])["state"] == "needs_rule"
    assert project([],events=[])["estimate"] is None


def test_rate_versions_follow_business_days_and_retail_uses_only_physical_movements():
    values=[(BASE+timedelta(days=1),10),(TODAY,5)]
    assert project(values,rules=[rule(),rule(TODAY,"4")])["estimated_used"] == 40
    manual=rule(rate="0",basis="manual")
    assert project([],rules=[manual])["estimate"] == 100


def test_awards_no_receipt_for_historical_orders_and_preserves_store_day_cutover():
    past=dict(number="closed",status="RECEIVED",lines=[dict(code=PRODUCT["code"],unit="包",ordered=2,shipped=2)])
    result=project([(BASE+timedelta(days=1),0)], [past])
    assert result["receivable"] == [] and result["received"] == 0 and result["in_transit_packs"] == 0
    t=datetime(2026,12,4,0,59,tzinfo=UTC)
    assert business_day("hxy-anyang-ziwei-001",t)==date(2026,12,3)
    assert business_day("hxy-anyang-ziwei-001",t+timedelta(minutes=1))==date(2026,12,4)
    assert business_day("hxy-anyang-huafu-002",t)==date(2026,12,4)
