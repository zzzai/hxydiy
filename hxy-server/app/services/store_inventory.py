"""Project branch stock from physical counts, confirmed receipts and daily attendance."""
from bisect import bisect_left, bisect_right
from collections import defaultdict
from datetime import UTC, date, timedelta
from decimal import Decimal, ROUND_CEILING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import Store
from app.models.manager_purchase import ManagerPurchaseRequest
from app.services.manager_supply_snapshot import timestamp
from app.services.store_returns import load_book, utc
from app.models.store_inventory import StoreStockEvent, StoreStockRule, StoreTrafficDay


ZERO = Decimal(0)
ONE_DAY = timedelta(days=1)


class ClosedTraffic:
    def __init__(self, observations):
        self.rows = {r.business_day: r for r in observations}
        self.days = sorted(self.rows)
        self.totals = [0]
        for day in self.days:
            self.totals.append(self.totals[-1] + self.rows[day].guests)

    def between(self, first, last):
        start = bisect_left(self.days, first)
        stop = bisect_right(self.days, last)
        return self.totals[stop] - self.totals[start], stop - start


def rate_usage(anchor, through, rules, traffic):
    """A count represents the closing balance; consumption begins the following day."""
    start = anchor + ONE_DAY
    if through < start:
        return ZERO, 0
    by_date = {r.effective_on: r for r in rules if r.effective_on <= through}
    switches = sorted({start, *(d for d in by_date if start < d <= through), through + ONE_DAY})
    rule = next((by_date[d] for d in sorted(by_date, reverse=True) if d <= start), None)
    used, missing = ZERO, 0
    for first, following in zip(switches, switches[1:]):
        rule = by_date.get(first, rule)
        expected = (following - first).days
        if rule is None:
            missing += expected
        elif rule.basis == "guest":
            guests, observed = traffic.between(first, following - ONE_DAY)
            used += rule.per_guest * guests
            missing += expected - observed
    return used, missing


def order_position(orders, sku, purchase_unit, registered):
    transit = pending = ZERO
    receivable = []
    comparable = True
    for order in orders:
        status = order["status"]
        if status == "CANCELLED":
            continue
        lines = [line for line in order["lines"] if line["code"] == sku]
        if not lines:
            continue
        if any(line["unit"] != purchase_unit for line in lines):
            if status not in {"RECEIVED", "COMPLETED"}:
                comparable = False
            continue
        shipped = sum((Decimal(str(line["shipped"])) for line in lines), ZERO)
        ordered = sum((Decimal(str(line["ordered"])) for line in lines), ZERO)
        received = registered.get(order["number"], ZERO)
        remaining = max(ZERO, shipped - received)
        if status in {"SHIPPED", "PARTIALLY_SHIPPED"}:
            transit += remaining
        if status in {"PENDING", "CONFIRMED", "PARTIALLY_SHIPPED"}:
            pending += max(ZERO, ordered - shipped)
    return transit, pending, receivable, comparable


def project_item(product, rules, events, traffic, orders, today, stale=False):
    current = next((r for r in reversed(rules) if r.effective_on <= today), None)
    counts = [e for e in events if e.kind == "count" and e.business_day <= today]
    anchor = counts[-1] if counts else None
    registered = defaultdict(lambda: ZERO)
    for event in events:
        if event.kind in {"receipt", "covered"} and event.business_day <= today:
            registered[event.source_order] += event.received_packs
    transit, pending, receivable, comparable = order_position(orders, product["code"], product["unit"], registered)
    through = today if today in traffic.rows else today - ONE_DAY
    def rule_view(rule):
        return None if not rule else {key: getattr(rule, key) for key in (
            "request_id", "basis", "area", "stock_unit", "purchase_unit", "pack_size", "per_guest", "safety", "target", "effective_on")}
    row = dict(code=product["code"], rule=rule_view(current), last_rule=rule_view(rules[-1] if rules else None), state="needs_rule" if not current else "needs_count",
               estimate=None, recommended_packs=None, estimated_used=None, missing_days=0,
               received=ZERO, issued=ZERO, loss=ZERO, returned=ZERO, in_transit_packs=transit, ordered_packs=pending,
               receivable=receivable, counted_on=anchor.business_day if anchor else None,
               counted=anchor.quantity if anchor else None, counted_unit=anchor.stock_unit if anchor else None,
               count_id=anchor.request_id if anchor else None, through=through, order_units_verified=comparable)
    if not anchor:
        known = [e for e in events if e.kind == "receipt" and e.business_day <= today]
        units = {e.stock_unit for e in known}
        if len(units) == 1:
            row["received"] = sum((e.quantity for e in known), ZERO)
            row["received_unit"] = units.pop()
        return row
    if not current:
        return row
    if current.purchase_unit != product["unit"] or current.stock_unit != anchor.stock_unit:
        return {**row, "state": "unit_changed"}
    first_usage_day = anchor.business_day + ONE_DAY
    if first_usage_day <= through and not any(r.effective_on <= first_usage_day for r in rules):
        return {**row, "state": "rule_gap"}
    def after_count(event):
        if event.business_day != anchor.business_day:
            return event.business_day > anchor.business_day
        when = event.source_received_at or event.created_at
        anchor_time = anchor.created_at
        return (when if when.tzinfo else when.replace(tzinfo=UTC)) > (
            anchor_time if anchor_time.tzinfo else anchor_time.replace(tzinfo=UTC))

    since_count = [e for e in events if e.kind in {"receipt", "issue", "loss", "return"}
                   and e.business_day <= today and after_count(e)]
    if any(e.kind == "return" and e.earliest_outbound is not None and e.earliest_outbound <= utc(anchor.created_at)
           for e in since_count):
        return {**row, "state": "return_check", "return_reason": "实盘与仓库退货记账之间缺少交接时间，请重新盘点。"}
    if any(e.stock_unit != current.stock_unit for e in since_count):
        return {**row, "state": "unit_changed"}
    received = sum((e.quantity for e in since_count if e.kind == "receipt"), ZERO)
    issued = sum((e.quantity for e in since_count if e.kind == "issue"), ZERO)
    loss = sum((e.quantity for e in since_count if e.kind == "loss"), ZERO)
    used, missing = rate_usage(anchor.business_day, through, rules, traffic)
    returned = sum((e.quantity for e in since_count if e.kind == "return"), ZERO)
    row.update(received=received, issued=issued, loss=loss, returned=returned, estimated_used=used, missing_days=missing)
    if missing:
        return {**row, "state": "missing_days"}
    balance = anchor.quantity + received - issued - loss - returned - used
    row.update(estimate=balance, state="ok")
    if balance < 0:
        return {**row, "state": "recount"}
    if balance > current.safety:
        return row
    if stale or not comparable:
        return {**row, "state": "check_supply"}
    gap = current.target - balance - (transit + pending) * current.pack_size
    suggested = (max(ZERO, gap) / current.pack_size).to_integral_value(rounding=ROUND_CEILING)
    return {**row, "state": "low" if suggested else ("covered" if transit or pending else "at_threshold"),
            "recommended_packs": suggested}


def purchase_positions(db, store_id, shelf_orders):
    orders = {order["number"]: order for order in shelf_orders}
    unresolved = set()
    purchases = db.scalars(select(ManagerPurchaseRequest).where(ManagerPurchaseRequest.store_id == store_id,
        ManagerPurchaseRequest.status.in_(("pending", "ordered"))))
    for purchase in purchases:
        if purchase.status == "pending":
            unresolved.update(item["code"] for item in purchase.items)
            continue
        receipt, quote = purchase.receipt, purchase.quote
        if not receipt or not quote:
            unresolved.update(item["code"] for item in purchase.items)
            continue
        number = receipt["order_no"]
        cached = orders.get(number)
        if cached and timestamp(cached["updated_at"]) >= timestamp(receipt["source_updated_at"]):
            continue
        if not cached and receipt["source_status"] in {"COMPLETED", "CANCELLED"}:
            continue
        dispatched = defaultdict(lambda: ZERO)
        for batch in receipt.get("shipments", []):
            for line in batch["lines"]:
                dispatched[line["code"]] += Decimal(str(line["shipped_qty"]))
        if not dispatched and receipt["source_status"] in {"PARTIALLY_SHIPPED", "SHIPPED"}:
            unresolved.update(item["code"] for item in purchase.items)
            continue
        orders[number] = {"number": number, "status": receipt["source_status"],
                          "updated_at": receipt["source_updated_at"],
                          "lines": [{"code": item["code"], "unit": item["unit"], "ordered": item["qty"],
                                     "shipped": dispatched[item["code"]]} for item in quote["lines"]]}
    return list(orders.values()), unresolved


def inventory_view(db: Session, store_id: int, shelf: dict, today: date):
    rules, events = defaultdict(list), defaultdict(list)
    for r in db.scalars(select(StoreStockRule).where(StoreStockRule.store_id == store_id)
                        .order_by(StoreStockRule.effective_on, StoreStockRule.revision)):
        rules[r.sku].append(r)
    for e in db.scalars(select(StoreStockEvent).where(StoreStockEvent.store_id == store_id)
                        .order_by(StoreStockEvent.business_day, StoreStockEvent.created_at, StoreStockEvent.request_id)):
        events[e.sku].append(e)
    traffic = ClosedTraffic(db.scalars(select(StoreTrafficDay).where(StoreTrafficDay.store_id == store_id,
                                StoreTrafficDay.business_day <= today).order_by(StoreTrafficDay.business_day, StoreTrafficDay.revision)))
    store = db.get(Store, store_id)
    movements, return_checks = load_book(db, store, shelf).stock_movements(store.store_code)
    for sku, items in movements.items():
        events[sku].extend(items)
    orders, unresolved = purchase_positions(db, store_id, shelf["orders"])
    rows = [project_item(p, rules[p["code"]], events[p["code"]], traffic, orders, today,
                         shelf["stale"] or p["code"] in unresolved)
            for p in shelf["products"]]
    for row in rows:
        if row["code"] in return_checks:
            row.update(state="return_check", estimate=None, recommended_packs=None,
                       return_reason="仓库退货记录尚未对齐，请在原采购单查看。")
    recent = [traffic.rows[d] for d in reversed(traffic.days[-14:])]
    return dict(store_id=store_id, business_day=today, as_of=shelf["as_of"], rows=rows,
                recent_guests=[dict(day=r.business_day, guests=r.guests, revision=r.revision, source=r.source) for r in recent])
