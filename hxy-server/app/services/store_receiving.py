"""Record physically verified supplier shipments once in the receiving store."""
import hashlib
import json
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid5

from fastapi import HTTPException
from sqlalchemy import select

from app.models import Store
from app.models.manager_purchase import ManagerPurchaseRequest
from app.models.store_inventory import StoreStockEvent, StoreStockRule
from app.services import manager_purchase as supplier
from app.services.manager_supply_snapshot import SHANGHAI, STORE_MAP

MAX_AMOUNT = Decimal("999999999999.9999")


def business_day(store_code, instant):
    local = instant.astimezone(SHANGHAI)
    if store_code == "hxy-anyang-ziwei-001":
        local -= timedelta(hours=9)
    return local.date()


def _source(shipment, snapshot, order_no, store_code):
    try:
        if (snapshot["store_code"] != store_code or snapshot["source_code"] != STORE_MAP[store_code][0]
                or snapshot["order_no"] != order_no):
            raise ValueError
        batches = [row for row in snapshot["shipments"] if row["shipment_id"] == shipment]
        if len(batches) != 1:
            raise ValueError
        row = batches[0]
        if row["status"] not in ("SHIPPED", "RECEIVED") or not 0 < len(row["lines"]) <= 500:
            raise ValueError
        signed = None
        if row["status"] == "RECEIVED":
            signed = datetime.fromisoformat(row["received_at"].replace("Z", "+00:00"))
            shipped = datetime.fromisoformat(row["shipped_at"].replace("Z", "+00:00"))
            if (not signed.tzinfo or not shipped.tzinfo or signed < shipped or
                    signed > datetime.now(UTC) + timedelta(minutes=5)):
                raise ValueError
        elif row["received_at"] is not None:
            raise ValueError
        units, quantities, line_ids = {}, defaultdict(Decimal), set()
        for line in row["lines"]:
            code, unit, line_id = line["code"], line["unit"], line["line_id"]
            qty = Decimal(str(line["shipped_qty"]))
            if (not code or not unit or not line_id or line_id in line_ids or
                    not qty.is_finite() or qty <= 0 or qty > MAX_AMOUNT or units.get(code, unit) != unit):
                raise ValueError
            units[code] = unit
            quantities[code] += qty
            line_ids.add(line_id)
        return {code: (units[code], qty) for code, qty in quantities.items()}, signed
    except (ValueError, KeyError, TypeError, AttributeError, InvalidOperation) as error:
        raise HTTPException(409, "无法核对这批货的门店、明细或签收时间，请查看原发货单。") from error


def _locked_store(db, store_id):
    db.execute(select(Store.id).where(Store.id == store_id).with_for_update()).scalar_one()


def _posted(db, store_id, shipment_id):
    return list(db.scalars(select(StoreStockEvent).where(StoreStockEvent.store_id == store_id,
        StoreStockEvent.source_shipment == shipment_id, StoreStockEvent.kind.in_(("receipt", "covered")))))


def receiving_progress(db, store_id, purchase_request_id):
    events = db.scalars(select(StoreStockEvent).where(StoreStockEvent.store_id == store_id,
        StoreStockEvent.source_purchase == str(purchase_request_id)).order_by(StoreStockEvent.created_at,
                                                                                StoreStockEvent.request_id))
    groups = defaultdict(list)
    for event in events:
        groups[event.source_shipment].append(event)
    progress = {}
    for shipment_id, rows in groups.items():
        final = [r for r in rows if r.kind in {"receipt", "covered"}]
        key = rows[-1].receipt_request_id
        last = final or [r for r in rows if r.receipt_request_id == key]
        covered = [r.sku for r in final if r.kind == "covered"]
        stocked = [r.sku for r in final if r.kind == "receipt"]
        if final:
            state = "stocked" if stocked else "included_in_count"
        else:
            state = "quantity_mismatch" if rows[-1].kind == "difference" else "pending"
        progress[shipment_id] = {"state": state, "request_id": last[0].receipt_request_id,
            "lines": [{"code": r.sku, "unit": r.source_unit, "actual": str(r.received_packs),
                       "expected": str(r.expected_packs)} for r in last],
            "covered_lines": covered, "stocked_lines": stocked}
    return progress


def confirm_delivery(db, staff_id, store, body, *, recovery_only=False):
    store_id, code = store.id, store.store_code
    purchase = db.get(ManagerPurchaseRequest, str(body.purchase_id))
    if not purchase or purchase.store_id != store_id or purchase.status != "ordered" or not purchase.receipt:
        raise HTTPException(404, "没有找到本店已确认的采购单。")
    order_no = purchase.receipt["order_no"]
    observed = {line.code: (line.unit, line.quantity) for line in body.lines}
    wire_lines = [{"code": sku, "unit": unit, "quantity": format(qty.normalize(), "f")}
                  for sku, (unit, qty) in sorted(observed.items())]
    payload = [store_id, str(body.purchase_id), body.shipment_id, wire_lines]
    signature = hashlib.sha256(json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()
    result = {"order_number": order_no, "shipment_id": body.shipment_id}
    key = str(body.request_id)

    def local_state():
        attempts = list(db.scalars(select(StoreStockEvent).where(StoreStockEvent.receipt_request_id == key)))
        if any(r.store_id != store_id or r.request_hash != signature for r in attempts):
            raise HTTPException(409, "此收货操作编号已用于其他清单。")
        applied = _posted(db, store_id, body.shipment_id)
        if applied:
            if {r.sku for r in applied} != set(observed) or any(r.request_hash != signature for r in applied):
                raise HTTPException(409, "该批已按另一份实收明细登记，请核对原记录。")
            result["covered_lines"] = [r.sku for r in applied if r.kind == "covered"]
            result["stocked_lines"] = [r.sku for r in applied if r.kind == "receipt"]
            return ("already_stocked" if result["stocked_lines"] else "included_in_count"), attempts
        if any(r.kind == "difference" for r in attempts):
            return "quantity_mismatch", attempts
        return None, attempts

    state, attempts = local_state()
    if state:
        return {**result, "state": state}
    try:
        snapshot = supplier.shipment_snapshot(code, order_no)
    except (supplier.Unavailable, supplier.SupplierError) as error:
        raise HTTPException(503, "暂时无法核对原发货单，可从同一笔采购稍后再查。") from error
    expected, signed = _source(body.shipment_id, snapshot, order_no, code)
    if expected.keys() != observed.keys() or any(observed[sku][0] != unit for sku, (unit, _) in expected.items()):
        raise HTTPException(422, "请逐项核对本批全部商品和单位。")
    if recovery_only and not signed:
        return {**result, "state": "awaiting_source"}
    _locked_store(db, store_id)
    state, attempts = local_state()
    if state:
        return {**result, "state": state}
    mismatch = expected != observed
    now = datetime.now(UTC)
    observed_day = business_day(code, signed or now)
    if not attempts:
        if recovery_only:
            raise HTTPException(409, "找不到店长确认的实收清单。")
        for sku, (unit, qty) in observed.items():
            rule = db.scalar(select(StoreStockRule).where(StoreStockRule.store_id == store_id,
                StoreStockRule.sku == sku, StoreStockRule.effective_on <= observed_day)
                .order_by(StoreStockRule.effective_on.desc(), StoreStockRule.revision.desc()).limit(1))
            if rule and rule.purchase_unit != unit:
                raise HTTPException(409, "此批订货单位与本店包装换算不同，请核对。")
            amount = qty * rule.pack_size if rule else qty
            if amount > MAX_AMOUNT or amount != amount.quantize(Decimal("0.0001")):
                raise HTTPException(422, "本批数量超出登记精度，请核对包装换算。")
            kind = "difference" if mismatch else "receive_try"
            row = StoreStockEvent(request_id=str(uuid5(body.request_id, kind + "/" + sku)),
                request_hash=signature, receipt_request_id=key, store_id=store_id, staff_id=staff_id,
                source_purchase=str(body.purchase_id), source_unit=unit,
                sku=sku, business_day=observed_day, created_at=now, kind=kind, quantity=amount,
                stock_unit=rule.stock_unit if rule else unit, source_order=order_no, source_shipment=body.shipment_id,
                expected_packs=expected[sku][1], received_packs=qty, note="")
            db.add(row)
    elif {r.sku for r in attempts} != set(expected) or any(r.expected_packs != expected[r.sku][1] for r in attempts):
        raise HTTPException(409, "原发货明细已有变化，请重新核对。")
    db.commit()
    if mismatch:
        return {**result, "state": "quantity_mismatch"}
    if not signed:
        try:
            snapshot = supplier.receive_shipment(code, order_no, body.shipment_id, wire_lines)
        except (supplier.Unavailable, supplier.SupplierError):
            try:
                snapshot = supplier.shipment_snapshot(code, order_no)
            except (supplier.Unavailable, supplier.SupplierError) as error:
                raise HTTPException(503, "原商城收货回执尚未取回，稍后查询同一发货批次。") from error
        final_lines, signed = _source(body.shipment_id, snapshot, order_no, code)
        if final_lines != expected or signed is None:
            raise HTTPException(409, "原商城尚未确认本批实收，库存未增加。")
    _locked_store(db, store_id)
    state, attempts = local_state()
    if state:
        return {**result, "state": state}
    result.update(covered_lines=[], stocked_lines=[])
    day = business_day(code, signed)
    for attempt in attempts:
        count = db.scalar(select(StoreStockEvent).where(StoreStockEvent.store_id == store_id,
            StoreStockEvent.sku == attempt.sku, StoreStockEvent.kind == "count")
            .order_by(StoreStockEvent.business_day.desc(), StoreStockEvent.created_at.desc(),
                      StoreStockEvent.request_id.desc()).limit(1))
        counted_at = (count.created_at if count and count.created_at.tzinfo else
                      count.created_at.replace(tzinfo=UTC) if count else None)
        covered = count and (count.business_day > day or (count.business_day == day and counted_at >= signed))
        result["covered_lines" if covered else "stocked_lines"].append(attempt.sku)
        db.add(StoreStockEvent(request_id=str(uuid5(UUID(attempt.request_id), "stocked")),
            request_hash=signature, receipt_request_id=key, store_id=store_id, staff_id=attempt.staff_id,
            source_purchase=attempt.source_purchase, source_unit=attempt.source_unit,
            sku=attempt.sku, business_day=business_day(code, signed), created_at=datetime.now(UTC),
            kind="covered" if covered else "receipt", quantity=attempt.quantity, stock_unit=attempt.stock_unit,
            source_order=order_no, source_shipment=body.shipment_id, source_received_at=signed,
            expected_packs=attempt.expected_packs, received_packs=attempt.received_packs, note=""))
    db.commit()
    return {**result, "state": "stocked" if result["stocked_lines"] else "included_in_count"}
