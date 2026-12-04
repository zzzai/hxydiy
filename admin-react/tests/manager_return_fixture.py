"""Seed the optional two-store return scenario in the loopback stock browser fixture."""
import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import UUID, uuid4


def install_return_scenario(app, snapshot_path, dist, now):
    from fastapi import Header, HTTPException, Request
    from fastapi.responses import FileResponse
    from fastapi.staticfiles import StaticFiles
    from sqlalchemy import select
    from app.api import manager_purchase
    from app.api.admin import create_staff_token
    from app.db.session import SessionLocal
    from app.models.manager_purchase import ManagerPurchaseRequest
    from app.models.store_inventory import StoreStockEvent, StoreStockRule
    from app.models.store_return import StoreReturnEvent
    from app.services.manager_supply_snapshot import FORMAT, STORE_MAP
    from app.services.store_receiving import business_day

    assert (dist / "index.html").is_file()
    with SessionLocal() as db:
        assert db.bind.url.drivername == "sqlite" and snapshot_path.parent == Path(db.bind.url.database).parent
    identifiers = {}
    credentials = {}
    snapshot = json.loads(snapshot_path.read_text())
    saved_receipts = {}
    signed = now - timedelta(hours=4)
    for store_id, (store_code, (_, store_name)) in enumerate(STORE_MAP.items(), 1):
        staff_id = store_id + 2
        token = create_staff_token(staff_id, "manager")
        order = "HXY20991204-91" + str(store_id).zfill(2)
        purchase = str(UUID(int=700 + store_id))
        credentials[token] = dict(id=staff_id, role="manager", name="合成店长", store_id=store_id, store_name=store_name)
        identifiers[store_id] = dict(token=token, staff=credentials[token], order=order, purchase=purchase)
        def shipment(suffix, products):
            tag = "RET-" + str(store_id) + "-" + suffix
            return dict(shipment_id=tag, shipment_no=tag, status="RECEIVED", shipped_at=(signed-timedelta(hours=4)).isoformat(),
                        received_at=signed.isoformat(), all_lines_visible=True, lines=[
                            dict(line_id=tag+"-"+code, order_item_id="item-"+code, code=code, name=name, unit=unit, shipped_qty=packs)
                            for code, name, unit, packs in products])
        first = shipment("A", [("S1","茶饮杯","包",5), ("S2","护理油","箱",3)])
        covered = shipment("B", [("S1","茶饮杯","包",1)])
        receipt = dict(order_no=order, total_milli=6000, source_status="RECEIVED", source_updated_at=now.isoformat(), shipments=[first, covered])
        saved_receipts[purchase] = receipt
        day = business_day(store_code, now)
        quote = dict(id="b"*64, total_milli=6000, warnings=[], lines=[
            dict(code="S1",name="茶饮杯",unit="包",qty=6,unit_price_milli=500,amount_milli=3000),
            dict(code="S2",name="护理油",unit="箱",qty=3,unit_price_milli=1000,amount_milli=3000)])
        with SessionLocal.begin() as db:
            if store_id == 1:
                starting_count = db.scalars(select(StoreStockEvent).where(StoreStockEvent.store_id == store_id,
                                            StoreStockEvent.sku == "S1", StoreStockEvent.kind == "count")).one()
                starting_count.created_at = now - timedelta(days=2)
            db.add(ManagerPurchaseRequest(request_id=purchase, store_id=store_id, staff_id=staff_id, status="ordered",
                items=[dict(code="S1",qty=6),dict(code="S2",qty=3)], quote=quote, receipt=receipt, created_at=signed, updated_at=now))
            if store_id == 1:
                for index in range(30):
                    archived_id = str(UUID(int=800 + index))
                    archived_no = "HXY20991104-" + str(1000 + index)
                    when = signed - timedelta(days=30-index)
                    archived = dict(order_no=archived_no,total_milli=6000,source_status="COMPLETED",source_updated_at=when.isoformat(),shipments=[])
                    saved_receipts[archived_id] = archived
                    db.add(ManagerPurchaseRequest(request_id=archived_id, store_id=store_id, staff_id=staff_id, status="ordered",
                        items=[dict(code="S1",qty=6),dict(code="S2",qty=3)], quote=quote, receipt=archived, created_at=when, updated_at=when))
            for code, unit, stock, factor in [("S1","包","只",10), ("S2","箱","瓶",6)]:
                if store_id != 1 or code != "S1":
                    db.add(StoreStockRule(request_id=str(uuid4()), request_hash="seed", staff_id=staff_id, store_id=store_id,
                        sku=code, effective_on=day-timedelta(days=3), revision=1, area="备品间", basis="manual", stock_unit=stock,
                        purchase_unit=unit, pack_size=factor, per_guest=0, safety=0, target=10, created_at=signed))
                    db.add(StoreStockEvent(request_id=str(uuid4()), request_hash="seed", staff_id=staff_id, store_id=store_id,
                        sku=code, kind="count", business_day=day-timedelta(days=2), quantity=50, stock_unit=stock, note="合成实盘", created_at=now-timedelta(days=2)))
            for batch, kind in [(first, "receipt"), (covered, "covered")]:
                request = str(uuid4())
                for row in batch["lines"]:
                    code, packs = row["code"], row["shipped_qty"]
                    db.add(StoreStockEvent(request_id=str(uuid4()), request_hash="seed", staff_id=staff_id, store_id=store_id, sku=code,
                        kind=kind, business_day=business_day(store_code, signed), quantity=packs*(10 if code=="S1" else 6),
                        stock_unit="只" if code=="S1" else "瓶", source_order=order, source_purchase=purchase, source_unit=row["unit"],
                        source_shipment=batch["shipment_id"], receipt_request_id=request, source_received_at=signed,
                        expected_packs=packs, received_packs=packs, note="合成已核对收货", created_at=signed))
        if store_id == 1:
            snapshot["stores"][store_code]["warehouse_returns"] = [
                dict(id="prior",number="TH-BASE-01",order=order,shipment=first["shipment_id"],
                     recorded_at=(now-timedelta(hours=2)).isoformat(),lines=[dict(code="S1",unit="包",packs="2")]),
                dict(id="unmatched",number="TH-CHECK-01",order=order,shipment="RET-1-X",
                     recorded_at=(now-timedelta(hours=2)).isoformat(),lines=[dict(code="S2",unit="箱",packs="1")])]

    snapshot_path.write_text(json.dumps(snapshot))
    original_exchange = manager_purchase.supply.exchange
    def exchange(store_code, request_id, action, **payload):
        receipt = saved_receipts.get(str(request_id))
        if receipt and action == "lookup":
            return dict(state="ordered", quote_id="b"*64, **receipt)
        return original_exchange(store_code, request_id, action, **payload)
    manager_purchase.supply.exchange = exchange

    @app.middleware("http")
    async def api_prefix(request: Request, call_next):
        if request.scope["path"].startswith("/api/v1/"):
            request.scope["path"] = request.scope["path"][len("/api/v1"):]
        return await call_next(request)

    app.mount("/admin/assets", StaticFiles(directory=dist / "assets"), name="compiled-assets")

    @app.get("/technician/store")
    def entry():
        return FileResponse(dist / "index.html")

    @app.get("/fixture/returns/session/{store_id}")
    def session(store_id: int):
        return identifiers[store_id]

    @app.get("/fixture/returns/ledger")
    def ledger():
        with SessionLocal() as db:
            return [dict(kind=r.kind,id=r.event_id,store=r.store_id,sku=r.sku,packs=str(r.packs),stock=str(r.stock_quantity),
                         shipment=r.shipment_id,document=r.document_no) for r in db.scalars(select(StoreReturnEvent).order_by(StoreReturnEvent.occurred_at))]

    @app.post("/fixture/returns/source/{mode}")
    def source(mode: str):
        if mode not in {"warehouse","stale","ready"}:
            raise HTTPException(400)
        if mode == "warehouse":
            branch = next(iter(snapshot["stores"].values()))
            instant = datetime.now(UTC).isoformat()
            if not any(d["id"] == "after" for d in branch["warehouse_returns"]):
                branch["warehouse_returns"].append(dict(id="after",number="TH-AFTER-01",order=identifiers[1]["order"],
                    shipment="RET-1-A",recorded_at=instant,lines=[dict(code="S1",unit="包",packs="1")]))
            snapshot["as_of"] = instant
        saved = copy.deepcopy(snapshot)
        if mode == "stale":
            saved["format"] = FORMAT
            saved["as_of"] = (now-timedelta(days=2)).isoformat()
            for branch in saved["stores"].values():
                branch.pop("warehouse_returns")
        snapshot_path.write_text(json.dumps(saved))
        return {"as_of":saved["as_of"]}

    def current(authorization):
        user = credentials.get((authorization or "").removeprefix("Bearer "))
        if not user:
            raise HTTPException(403)
        return user

    @app.get("/staff-workbench/capabilities")
    def capabilities(authorization: str | None = Header(None)):
        user = current(authorization)
        return dict(store_id=user["store_id"],staff_id=user["id"],training=False,feedback=False,followups=False)

    @app.get("/admin/v2/manager/today")
    def today(authorization: str | None = Header(None)):
        user = current(authorization)
        return dict(store_id=user["store_id"], staff_id=user["id"], business_date=now.date(), as_of=now.isoformat(),
                    issues=[],areas=[],followups=[],followups_available=True)

    @app.get("/admin/v2/manager/daily/team")
    def team(authorization: str | None = Header(None)):
        current(authorization)
        return {"technicians":[]}

    @app.get("/admin/v2/manager/daily/recordings")
    def recordings(authorization: str | None = Header(None)):
        return dict(store_id=current(authorization)["store_id"], business_date=now.date(), items=[],legacy_count=0,day_complete=False)
