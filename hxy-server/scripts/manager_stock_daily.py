"""Summarize verified stock alerts and recover already signed, locally confirmed shipments."""
import argparse
from collections import Counter
from datetime import UTC, datetime
from hashlib import sha256
import json

from fastapi import HTTPException
from sqlalchemy import select

from app.api.manager_supply import shelf_for_store
from app.api.store_inventory import ShipmentInput
from app.db.session import SessionLocal
from app.models import Store
from app.models.store_inventory import StoreStockEvent
from app.services.manager_supply_snapshot import STORE_MAP
from app.services.store_digest_delivery import deliver_store_digest
from app.services.store_inventory import inventory_view
from app.services.store_returns import load_book
from app.services.store_receiving import business_day, confirm_delivery


def recover_receipts(factory, store_id):
    results = Counter()
    applied = select(StoreStockEvent.source_shipment).where(
        StoreStockEvent.store_id == store_id, StoreStockEvent.kind.in_(("receipt","covered")))
    with factory() as db:
        attempts = list(db.scalars(select(StoreStockEvent.receipt_request_id).where(
            StoreStockEvent.store_id == store_id, StoreStockEvent.kind == "receive_try",
            StoreStockEvent.source_shipment.not_in(applied)).distinct()))
    for key in attempts:
        with factory() as db:
            rows = list(db.scalars(select(StoreStockEvent).where(StoreStockEvent.store_id == store_id,
                StoreStockEvent.receipt_request_id == key, StoreStockEvent.kind == "receive_try")))
            first = rows[0]
            body = ShipmentInput.model_validate(dict(store_id=store_id, request_id=key,
                purchase_id=first.source_purchase, shipment_id=first.source_shipment, lines=[
                    dict(code=r.sku, unit=r.source_unit, quantity=r.received_packs) for r in rows]))
            try:
                result = confirm_delivery(db, first.staff_id, db.get(Store, store_id), body, recovery_only=True)
                results[result["state"]] += 1
            except HTTPException:
                results["requires_check"] += 1
    return dict(results)


def run_store(factory, store_id, *, dispatch=False, recover=False):
    repaired = recover_receipts(factory, store_id) if recover else {}
    with factory() as db:
        store = db.get(Store, store_id)
        shelf = shelf_for_store(store)
        if not shelf["available"] or shelf["stale"]:
            return dict(store_id=store_id, state="awaiting_feed", recovery=repaired)
        if recover and shelf.get("warehouse_returns"):
            db.execute(select(Store.id).where(Store.id == store_id).with_for_update()).scalar_one()
            book = load_book(db, store, shelf)
            book.save_documents(db)
            db.commit()
        day = business_day(store.store_code, datetime.now(UTC))
        snapshot = inventory_view(db, store_id, shelf, day)
        names = {p["code"]: p["name"] for p in shelf["products"]}
    low = [r for r in snapshot["rows"] if r["state"] == "low" and r["recommended_packs"]]
    delivery = {}
    if low and dispatch:
        key = sha256(json.dumps([(r["code"], str(r["recommended_packs"])) for r in sorted(low,key=lambda x:x["code"])]).encode()).hexdigest()
        summary = "、".join(names[r["code"]] for r in low[:3])
        delivery = deliver_store_digest(factory, store_id=store_id, topic="stock_alert", business_day=day,
            content_key=key, title="门店补货提醒", description=f"{summary}等{len(low)}种货品达到预警线。打开货架可查看预计余量、在途和建议订货量。")
    return dict(store_id=store_id, state="ready", low_count=len(low), recovery=repaired, delivery=delivery)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dispatch", action="store_true")
    parser.add_argument("--recover-signed", action="store_true")
    args = parser.parse_args()
    with SessionLocal() as db:
        stores = list(db.scalars(select(Store.id).where(Store.store_code.in_(STORE_MAP)).order_by(Store.id)))
    for store_id in stores:
        print(json.dumps(run_store(SessionLocal, store_id, dispatch=args.dispatch, recover=args.recover_signed), sort_keys=True))


if __name__ == "__main__":
    main()
