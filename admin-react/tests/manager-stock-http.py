"""Loopback-only stock UI fixture using the application routers and a fresh SQLite database."""
import base64
import json
import os
import secrets
import sys
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path
from uuid import uuid4


def serve():
    import uvicorn

    with tempfile.TemporaryDirectory(prefix="hxy-stock-ui-") as temporary:
        os.environ.update(DATABASE_URL="sqlite:///" + str(Path(temporary, "fixture.db")),
                          JWT_SECRET=secrets.token_hex(40), ENVIRONMENT="test")
        sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "hxy-server"))
        from fastapi import FastAPI
        from app.api import manager_purchase, manager_supply, store_inventory, store_returns
        from app.api.admin import create_staff_token
        from app.db.session import Base, SessionLocal, engine
        from app.models import Staff, StaffScopeAssignment, Store
        from app.models.store_inventory import StoreStockEvent, StoreStockRule
        from app.services.manager_supply_snapshot import FORMAT_V2, STORE_MAP

        assert engine.url.drivername == "sqlite" and engine.url.database.startswith(temporary)
        Base.metadata.create_all(engine)
        now = datetime.now(UTC)
        codes = list(STORE_MAP)
        today = store_inventory.business_day(codes[0], now)
        with SessionLocal.begin() as db:
            for i, code in enumerate(codes, 1):
                db.add(Store(id=i, store_code=code, name="合成门店" + str(i), address="Synthetic", status="open"))
                db.flush()
                db.add(Staff(id=i+2, store_id=i, username="stock-test-" + str(i), name="合成店长", password_hash="unused", role="manager"))
                db.flush()
                db.add(StaffScopeAssignment(id=i+2, staff_id=i+2, scope_type="store", scope_id=i, role="store_manager", status="active"))
            db.add(StoreStockRule(request_id=str(uuid4()), request_hash="seed", staff_id=3, store_id=1, sku="S1",
                                  effective_on=today - timedelta(days=3), revision=1, area="备品间", basis="guest", stock_unit="只",
                                  purchase_unit="包", pack_size=10, per_guest=1, safety=45, target=110, created_at=now))
            db.add(StoreStockEvent(request_id=str(uuid4()), request_hash="seed", staff_id=3, store_id=1, sku="S1",
                                   business_day=today - timedelta(days=2), kind="count", quantity=40, stock_unit="只", note="合成实盘", created_at=now))
        photo = Path(__file__).resolve().parents[2] / "diy-web/public/assets/herbal-heat-pack.webp"
        thumb = "data:image/webp;base64," + base64.b64encode(photo.read_bytes()).decode()
        products = [dict(code="S1", name="茶饮杯", spec="10只装", unit="包", category="耗材类", image=thumb),
                    dict(code="S2", name="护理油", spec="6瓶装", unit="箱", category="销售品", image=None)]
        def order(number, status, ordered, shipped):
            return dict(number=number, status=status, updated_at=now.isoformat(),
                        lines=[dict(code="S1", name="茶饮杯", unit="包", ordered=ordered, shipped=shipped)])
        orders = [order("HXY20991203-8001", "RECEIVED", 2, 2), order("HXY20991203-8002", "SHIPPED", 2, 2), order("HXY20991203-8003", "CONFIRMED", 1, 0)]
        manager_purchase.supply.CREDENTIALS = Path(temporary, "unused-source-credentials")
        order_no = "HXY20991204-9001"
        def batch(tag, quantity, received):
            return dict(shipment_id=tag, shipment_no=tag, status="RECEIVED" if received else "SHIPPED",
                shipped_at=(now - timedelta(minutes=3)).isoformat(), received_at=now.isoformat() if received else None,
                all_lines_visible=True, lines=[dict(line_id=tag + "-L", order_item_id="synthetic-line", code="S1",
                    name="茶饮杯", unit="包", shipped_qty=quantity)])
        shipments = [batch("TEST-BATCH-1", 2, True), batch("TEST-BATCH-2", 4, False)]
        manager_purchase.supply.connection = lambda store: None
        def fixture_exchange(store_code, request_id, action, **payload):
            if store_code != codes[0]:
                raise manager_purchase.supply.Unavailable()
            if action == "preview":
                lines = [dict(**item, name="茶饮杯", unit="包", unit_price_milli=12345,
                              amount_milli=int(item["qty"] * 12345)) for item in payload["items"]]
                return dict(state="quoted", quote=dict(id="a"*64, total_milli=sum(r["amount_milli"] for r in lines), lines=lines, warnings=[]))
            view = dict(source_status="SHIPPED", order_no=order_no, source_updated_at=now.isoformat(), shipments=shipments)
            if action == "confirm":
                snapshot = json.loads(manager_supply.SNAPSHOT.read_text())
                branch_orders = snapshot["stores"][store_code]["orders"]
                if not any(item["number"] == order_no for item in branch_orders):
                    branch_orders.append(order(order_no, "SHIPPED", 6, 6))
                    manager_supply.SNAPSHOT.write_text(json.dumps(snapshot))
            if action in {"lookup", "confirm"}:
                return dict(state="ordered", quote_id="a"*64, total_milli=74070, **view)
            if action == "order_lookup":
                return dict(state="shipment_snapshot", **view)
            raise manager_purchase.supply.Unavailable()
        manager_purchase.supply.exchange = fixture_exchange
        manager_supply.SNAPSHOT = Path(temporary, "shelf.json")
        manager_supply.SNAPSHOT.write_text(json.dumps(dict(format=FORMAT_V2, as_of=now.isoformat(), products=products,
            stores={code: dict(source_code=STORE_MAP[code][0], orders=orders if i == 0 else [], warehouse_returns=[]) for i, code in enumerate(codes)})))
        app = FastAPI()
        app.include_router(manager_purchase.router)
        app.include_router(manager_supply.router)
        app.include_router(store_inventory.router)
        app.include_router(store_returns.router)
        if os.environ.get('MANAGER_RETURN_DIST'):
            from manager_return_fixture import install_return_scenario
            install_return_scenario(app, manager_supply.SNAPSHOT, Path(os.environ['MANAGER_RETURN_DIST']), now)

        @app.get("/fixture/session")
        def session():
            return {"token": create_staff_token(3, "manager"), "day": today.isoformat(),
                    "yesterday": (today-timedelta(days=1)).isoformat()}

        @app.get("/fixture/observations")
        def inspect():
            from sqlalchemy import select
            from app.models.store_inventory import StoreTrafficDay
            with SessionLocal() as db:
                return {"events": [dict(sku=e.sku, kind=e.kind, quantity=float(e.quantity), source_order=e.source_order)
                                   for e in db.scalars(select(StoreStockEvent).order_by(StoreStockEvent.created_at))],
                        "traffic": [r.guests for r in db.scalars(select(StoreTrafficDay).order_by(StoreTrafficDay.created_at))]}

        uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("MANAGER_STOCK_TEST_PORT", "18436")), log_level="warning")


if __name__ == "__main__":
    serve()
