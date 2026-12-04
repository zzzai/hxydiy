"""Reconcile physical handoffs and original warehouse documents per signed shipment and SKU."""
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models.manager_purchase import ManagerPurchaseRequest
from app.models.store_inventory import StoreStockEvent
from app.models.store_return import StoreReturnEvent
from app.services.manager_supply_snapshot import timestamp
from app.services.store_receiving import MAX_AMOUNT, business_day

ZERO = Decimal(0)
PRECISION = Decimal("0.0001")
DOCUMENT_NAMESPACE = UUID("ab95db34-7242-4da9-a605-2ee444c1b172")


def utc(value):
    return value.astimezone(UTC) if value.tzinfo else value.replace(tzinfo=UTC)


def number(value):
    return format(value.normalize(), "f")


@dataclass(frozen=True)
class StockDebit:
    sku: str
    quantity: Decimal
    stock_unit: str
    source_received_at: datetime
    business_day: date
    earliest_outbound: datetime | None
    kind: str = "return"


@dataclass
class ReturnLine:
    receipt: StoreStockEvent
    stored: list = field(default_factory=list)
    incoming: list = field(default_factory=list)
    problem: str | None = None

    def stock_amount(self, packs):
        amount = packs * self.receipt.quantity / self.receipt.received_packs
        if amount <= ZERO or amount > MAX_AMOUNT or amount != amount.quantize(PRECISION):
            raise ValueError("退货数量无法按这批原入库单位精确换算。")
        return amount

    def account(self, include_incoming=True):
        # Match quantities in chronological order. A later handoff is a new physical movement.
        events = list(self.stored)
        if include_incoming and not self.problem:
            events.extend(self.incoming)
        events.sort(key=lambda e: (utc(e.occurred_at), e.kind != "handoff", e.event_id))
        handed, warehouse, transit = ZERO, ZERO, ZERO
        debits = []
        for event in events:
            if event.kind == "handoff":
                handed += event.packs
                transit += event.packs
                debit = event.packs
            else:
                warehouse += event.packs
                paired = min(transit, event.packs)
                transit -= paired
                debit = event.packs - paired
            if debit:
                debits.append((event, self.stock_amount(debit)))
        return events, handed, warehouse, transit, debits

    def view(self):
        events, handed, warehouse, transit, _ = self.account()
        r = self.receipt
        return dict(code=r.sku, unit=r.source_unit, received_packs=number(r.received_packs),
                    handed_packs=number(handed), warehouse_packs=number(warehouse),
                    in_transit_packs=number(transit), remaining_packs=number(max(ZERO, r.received_packs - warehouse - transit)),
                    blocked_reason=self.problem, events=[
                        dict(kind=e.kind, at=utc(e.occurred_at).isoformat(), packs=number(e.packs), document=e.document_no)
                        for e in reversed(events)])


@dataclass
class ReturnBook:
    source_ready: bool
    as_of: str | None
    lines: dict
    unmatched: dict

    def save_documents(self, db):
        for group in self.lines.values():
            if not group.problem:
                db.add_all(group.incoming)

    def stock_movements(self, store_code):
        movements = defaultdict(list)
        blocked = set()
        for group in self.lines.values():
            if group.problem or not self.source_ready:
                blocked.add(group.receipt.sku)
            for event, amount in group.account()[-1]:
                instant = utc(event.occurred_at)
                movements[event.sku].append(StockDebit(event.sku, amount, event.stock_unit, instant,
                                                       business_day(store_code, instant),
                                                       utc(group.receipt.source_received_at) if event.kind == "warehouse" else None))
        for items in self.unmatched.values():
            blocked.update(row["code"] for row in items)
        return movements, blocked

    def view(self, purchase):
        order = purchase.receipt["order_no"]
        shipments = defaultdict(list)
        for (order_no, shipment, _), group in sorted(self.lines.items()):
            if order_no == order and group.receipt.source_purchase == purchase.request_id:
                shipments[shipment].append(group.view())
        return dict(store_id=purchase.store_id, purchase_id=purchase.request_id, order_number=order,
                    source_ready=self.source_ready, as_of=self.as_of,
                    shipments=[dict(shipment_id=key, lines=rows) for key, rows in shipments.items()],
                    unmatched=self.unmatched.get(order, []))


def _approved_purchases(db, store_id):
    rows = db.execute(select(ManagerPurchaseRequest.request_id, ManagerPurchaseRequest.receipt["order_no"].as_string())
                      .where(ManagerPurchaseRequest.store_id == store_id, ManagerPurchaseRequest.status == "ordered"))
    return {key: order_no for key, order_no in rows if order_no}


def load_book(db, store, shelf):
    orders = _approved_purchases(db, store.id)
    receipts = db.scalars(select(StoreStockEvent).where(StoreStockEvent.store_id == store.id,
                           StoreStockEvent.kind.in_(("receipt", "covered"))))
    groups = {(r.source_order, r.source_shipment, r.sku): ReturnLine(r) for r in receipts
              if r.source_purchase in orders and orders[r.source_purchase] == r.source_order}
    saved = {}
    for e in db.scalars(select(StoreReturnEvent).where(StoreReturnEvent.store_id == store.id)):
        group = groups.get((e.order_no, e.shipment_id, e.sku))
        if group is not None and e.purchase_id == group.receipt.source_purchase:
            group.stored.append(e)
            if e.kind == "warehouse":
                saved[e.document_id, e.sku] = (e, group)
    docs = shelf.get("warehouse_returns")
    ready = bool(shelf.get("available") and not shelf.get("stale") and isinstance(docs, list))
    book = ReturnBook(ready, shelf.get("as_of"), groups, defaultdict(list))
    if not ready:
        return book

    seen, conflicting_docs = set(), set()
    eligible_orders = set(orders.values())
    now = datetime.now(UTC)
    for doc in docs:
        if doc["order"] not in eligible_orders:
            continue
        at = timestamp(doc["recorded_at"])
        for item in doc["lines"]:
            code, unit = item["code"], item["unit"]
            key = (doc["id"], code)
            seen.add(key)
            group = groups.get((doc["order"], doc["shipment"], code))
            prior = saved.get(key)
            packs = Decimal(str(item["packs"]))
            if prior:
                e, old = prior
                if (old is not group or e.document_no != doc["number"] or utc(e.occurred_at) != at
                        or e.packs != packs or e.unit != unit):
                    old.problem = "仓库退货单已变更，请核对原单。"
                    conflicting_docs.add(doc["id"])
                    if group:
                        group.problem = old.problem
                if old is group:
                    continue
            if group is None:
                book.unmatched[doc["order"]].append(dict(document=doc["number"], shipment_id=doc["shipment"],
                    code=code, reason="这条仓库回执尚无对应的本店实收明细。"))
                conflicting_docs.add(doc["id"])
                continue
            r = group.receipt
            if unit != r.source_unit or at < utc(r.source_received_at):
                group.problem = "仓库回执的单位或时间与原收货批次不一致，请核对原单。"
                conflicting_docs.add(doc["id"])
                continue
            try:
                amount = group.stock_amount(packs)
            except (ValueError, InvalidOperation):
                group.problem = "这条回执无法按原入库单位换算，请核对仓库原单。"
                conflicting_docs.add(doc["id"])
                continue
            group.incoming.append(StoreReturnEvent(
                event_id=str(uuid5(DOCUMENT_NAMESPACE, f"{store.id}/{doc['id']}/{code}")), kind="warehouse",
                store_id=store.id, purchase_id=r.source_purchase, order_no=r.source_order, shipment_id=r.source_shipment,
                sku=code, unit=unit, packs=packs, stock_unit=r.stock_unit, stock_quantity=amount,
                document_id=doc["id"], document_no=doc["number"], occurred_at=at, recorded_at=now))
    for key in saved.keys() - seen:
        event, group = saved[key]
        group.problem = "原商城本次未列出已登记的退货明细，请核对原单。"
        conflicting_docs.add(event.document_id)
    for group in groups.values():
        if group.incoming and not group.problem:
            _, _, warehouse, transit, _ = group.account()
            if warehouse + transit > group.receipt.received_packs:
                group.problem = "累计退货已超过这批实收数量，请核对原单。"
    # A document is accepted as a whole. Follow dependencies across shared lines.
    changes = True
    while changes:
        changes = False
        for group in groups.values():
            documents = {e.document_id for e in group.incoming}
            if group.problem:
                new_conflicts = documents - conflicting_docs
                if new_conflicts:
                    conflicting_docs.update(new_conflicts)
                    changes = True
            elif documents & conflicting_docs:
                group.problem = "同一退货单有明细尚未对上，请先核对原单。"
                changes = True
    return book


def original_purchase(db, store, purchase_id):
    p = db.get(ManagerPurchaseRequest, str(purchase_id))
    if not p or p.store_id != store.id or p.status != "ordered" or not p.receipt or not p.receipt.get("order_no"):
        raise HTTPException(404, "没有找到本店已确认的采购单。")
    return p


def replay_handoff(previous, store_id, purchase_id, body):
    if previous is not None:
        if (previous.kind != "handoff" or previous.store_id != store_id or previous.purchase_id != purchase_id
                or previous.shipment_id != body.shipment_id or previous.sku != body.code
                or previous.unit != body.unit or previous.packs != body.packs):
            raise HTTPException(409, "这个操作编号已用于另一份交接，请重新核对。")
        return dict(state="already_recorded", request_id=str(body.request_id))
    return None


def record_handoff(db, store, staff_id, purchase, body, shelf):
    key = str(body.request_id)
    store_id, purchase_id = store.id, purchase.request_id
    prior = replay_handoff(db.get(StoreReturnEvent, key), store_id, purchase_id, body)
    if prior:
        return prior
    book = load_book(db, store, shelf)
    if not book.source_ready:
        raise HTTPException(503, "仓库退货记录尚未更新，请稍后用原请求重试。")
    group = book.lines.get((purchase.receipt["order_no"], body.shipment_id, body.code))
    if not group or group.receipt.source_purchase != purchase.request_id or group.receipt.source_unit != body.unit:
        raise HTTPException(409, "请从本店已核对入库的原发货批次选择商品。")
    if group.problem:
        raise HTTPException(409, group.problem)
    _, _, warehouse, transit, _ = group.account()
    if body.packs > group.receipt.received_packs - warehouse - transit:
        raise HTTPException(409, "本次交出数量超过原批次可退数量，请核对。")
    try:
        amount = group.stock_amount(body.packs)
    except (ValueError, InvalidOperation) as error:
        raise HTTPException(422, "数量无法按这批原入库单位精确换算。") from error
    now = datetime.now(UTC)
    book.save_documents(db)
    db.add(StoreReturnEvent(event_id=key, kind="handoff", store_id=store.id, staff_id=staff_id,
        purchase_id=purchase.request_id, order_no=purchase.receipt["order_no"], shipment_id=body.shipment_id,
        sku=body.code, unit=body.unit, packs=body.packs, stock_unit=group.receipt.stock_unit, stock_quantity=amount,
        occurred_at=now, recorded_at=now))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        # A conflicting UUID can arrive under a different store lock.
        prior = replay_handoff(db.get(StoreReturnEvent, key), store_id, purchase_id, body)
        if prior:
            return prior
        raise
    return dict(state="recorded", request_id=key)
