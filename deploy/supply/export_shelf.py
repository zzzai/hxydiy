#!/usr/bin/python3
"""Produce the restricted HXY catalogue and each branch's own order receipts."""
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from hxy_shelf_contract import FORMAT, FORMAT_V2, MAX_BYTES, STORE_MAP, validate_snapshot

APP = Path("/opt/hxydhjxc")
WAREHOUSE = ("001", "荷小悦仓")
IMAGE_PATH = re.compile(r"/api/uploads/products/([A-Za-z0-9_-]+\.(?:jpe?g|webp|png))", re.I)


def iso_millis(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()
    raise ValueError("Unknown upstream time representation")


def _confirmed_orders(connection):
    """Only an ordered receipt from the checkout transaction proves DIY origin."""
    codes = tuple(source for source, _ in STORE_MAP.values())
    rows = connection.execute("""
        SELECT r.storeCode, json_extract(r.receipt,'$.state') AS state,
               o.id AS order_id, s.code AS order_store
        FROM DiyPurchaseReceipt r
        LEFT JOIN "Order" o ON o.orderNo=json_extract(r.receipt,'$.order_no')
        LEFT JOIN Store s ON s.id=o.storeId
        WHERE (r.storeCode IN (?,?) OR s.code IN (?,?)) AND r.receipt IS NOT NULL
    """, (*codes, *codes))
    confirmed = {}
    for row in rows:
        if row["state"] == "rejected":
            continue
        order = row["order_id"]
        if (row["state"] != "ordered" or not order or row["order_store"] != row["storeCode"]
                or order in confirmed):
            raise ValueError("Invalid DIY order receipt")
        confirmed[order] = row["storeCode"]
    return confirmed


def _pack_quantity(raw):
    if not isinstance(raw, (int, float)):
        raise ValueError("Missing warehouse return quantity")
    quantity = Decimal(str(raw))
    if not quantity.is_finite() or quantity <= 0:
        raise ValueError("Invalid warehouse return quantity")
    rounded = quantity.quantize(Decimal("0.01"))
    # The source records hundredths as SQLite REAL, including batch subtraction residue.
    if abs(quantity - rounded) > Decimal("0.00000001"):
        raise ValueError("Unsupported warehouse return precision")
    return rounded


def _return_lines(connection, doc, returned):
    rows = connection.execute("""
        SELECT l.productId, l.code, l.unit, l.qty, p.code AS product_code, p.warehouseId,
               (SELECT SUM(i.pickedQty) FROM PickListItem i JOIN OrderItem oi ON oi.id=i.orderItemId
                WHERE i.pickListId=:pick AND i.productId=l.productId AND oi.productId=l.productId
                  AND oi.orderId=:order_id AND coalesce(oi.warehouseId,p.warehouseId)=:warehouse
                  AND i.code=l.code AND oi.code=l.code AND i.unit=l.unit AND oi.unit=l.unit
                  AND i.pickedQty>0) AS picked,
               EXISTS (SELECT 1 FROM StockDocLine sale
                       WHERE sale.docId=:sale AND sale.productId=l.productId
                         AND sale.code=l.code AND sale.unit=l.unit AND sale.qty>0
                         AND (l.batchNo IS NULL OR sale.batchNo=l.batchNo)) AS sold
        FROM StockDocLine l LEFT JOIN Product p ON p.id=l.productId
        WHERE l.docId=:id ORDER BY l.code,l.unit,l.id
    """, doc)
    totals = {}
    for line in rows:
        if (line["product_code"] != line["code"] or line["warehouseId"] != doc["warehouse"]
                or line["picked"] is None or not line["sold"]):
            raise ValueError("Warehouse return line does not match its shipment")
        key = (line["code"], line["unit"])
        qty = _pack_quantity(line["qty"])
        totals[key] = totals.get(key, 0) + qty
        original = (doc["pick"], line["productId"], *key)
        returned[original] = returned.get(original, 0) + qty
        if returned[original] > _pack_quantity(line["picked"]):
            raise ValueError("Warehouse returns exceed dispatched quantity")
    if not totals or any(qty <= 0 for qty in totals.values()):
        raise ValueError("Warehouse return has no positive lines")
    return [{"code": code, "unit": unit, "packs": format(qty, "f").rstrip("0").rstrip(".")}
            for (code, unit), qty in totals.items()]


def _warehouse_returns(connection, warehouse):
    confirmed = _confirmed_orders(connection)
    result = {source: [] for source, _ in STORE_MAP.values()}
    rows = connection.execute("""
        WITH branches AS (SELECT id FROM Store WHERE code IN (?,?))
        SELECT d.id, d.docNo, d.docDate, d.supplierId, d.orderId AS order_id,
               d.pickListId AS pick, d.shipmentId AS shipment, ds.code AS doc_store,
               o.orderNo, os.code AS order_store, k.orderId AS pick_order, k.status AS pick_status,
               k.shipmentId AS pick_shipment, w.id AS warehouse, sh.orderId AS shipment_order,
               sh.status AS shipment_status, sale.id AS sale
        FROM StockDoc d
        LEFT JOIN Store ds ON ds.id=d.storeId
        LEFT JOIN "Order" o ON o.id=d.orderId
        LEFT JOIN Store os ON os.id=o.storeId
        LEFT JOIN PickList k ON k.id=d.pickListId
        LEFT JOIN Warehouse w ON w.id=k.warehouseId
        LEFT JOIN "Order" po ON po.id=k.orderId
        LEFT JOIN Shipment sh ON sh.id=d.shipmentId
        LEFT JOIN "Order" so ON so.id=sh.orderId
        LEFT JOIN StockDoc sale ON sale.id=k.stockDocId AND sale.type='SALES_OUT'
             AND sale.status='DONE' AND sale.storeId=d.storeId AND sale.orderId=d.orderId
             AND sale.pickListId=d.pickListId AND sale.shipmentId=d.shipmentId
        WHERE d.type='CUSTOMER_RETURN' AND d.status='DONE'
          AND (d.storeId IN branches OR o.storeId IN branches OR po.storeId IN branches OR so.storeId IN branches)
        ORDER BY d.docDate,d.id
    """, tuple(result))
    returned = {}
    for row in rows:
        order = row["order_id"]
        if not row["orderNo"]:
            raise ValueError("Warehouse return has no identifiable original order")
        if order not in confirmed:
            if row["pick_order"] in confirmed or row["shipment_order"] in confirmed:
                raise ValueError("Warehouse return has conflicting original orders")
            continue
        if (row["doc_store"] != confirmed[order] or row["order_store"] != confirmed[order]
                or row["supplierId"] is not None or row["pick_order"] != order
                or row["shipment_order"] != order or row["pick_status"] != "SHIPPED"
                or row["pick_shipment"] != row["shipment"] or row["shipment_status"] not in ("SHIPPED", "RECEIVED")
                or not row["warehouse"] or not row["sale"]):
            raise ValueError("Warehouse return does not match its original order and shipment")
        lines = _return_lines(connection, dict(row), returned)
        if row["warehouse"] == warehouse:
            result[confirmed[order]].append({"id": row["id"], "number": row["docNo"], "order": row["orderNo"],
                                            "shipment": row["shipment"], "recorded_at": iso_millis(row["docDate"]),
                                            "lines": lines})
    return result


def capture(connection, now, output_format=FORMAT_V2):
    if output_format not in (FORMAT, FORMAT_V2):
        raise ValueError("Unsupported snapshot format")
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA query_only=ON")
    connection.execute("BEGIN")
    try:
        warehouse = connection.execute("SELECT id,name FROM Warehouse WHERE code=?", (WAREHOUSE[0],)).fetchone()
        if not warehouse or warehouse["name"] != WAREHOUSE[1]:
            raise ValueError("Warehouse mapping conflict")
        wid = warehouse["id"]
        products, images = [], {}
        for r in connection.execute("""
            SELECT p.code,p.name,p.spec,p.unit,p.imageUrl,c.name AS category
            FROM Product p LEFT JOIN Category c ON c.id=p.categoryId
            WHERE p.warehouseId=? AND p.status='ACTIVE' ORDER BY p.sort,p.code
        """, (wid,)):
            products.append({k:r[k] or "" for k in ("code","name","unit","spec","category")})
            products[-1]["image"] = None
            match = IMAGE_PATH.fullmatch(r["imageUrl"] or "")
            if match:
                images[r["code"]] = match[1]
        stores = {}
        window = int((now - timedelta(days=90)).timestamp() * 1000)
        for diy, (source,name) in STORE_MAP.items():
            store = connection.execute("SELECT id,name,status FROM Store WHERE code=?", (source,)).fetchone()
            if not store or store["name"] != name or store["status"] != "ACTIVE":
                raise ValueError("Store identity mismatch")
            rows = connection.execute("""
                SELECT o.orderNo,o.status,o.updatedAt,i.code,i.name,i.unit,i.qty,i.shippedQty
                FROM "Order" o JOIN OrderItem i ON i.orderId=o.id JOIN Product p ON p.id=i.productId
                WHERE o.storeId=? AND coalesce(i.warehouseId,p.warehouseId)=?
                  AND (o.updatedAt>=? OR o.status NOT IN ('RECEIVED','COMPLETED','CANCELLED'))
                ORDER BY o.updatedAt DESC,o.orderNo,i.id
            """, (store["id"],wid,window))
            orders = {}
            for r in rows:
                number = r["orderNo"]
                if number not in orders:
                    orders[number] = {"number":number, "status":r["status"], "updated_at":iso_millis(r["updatedAt"]), "lines":[]}
                orders[number]["lines"].append({"code":r["code"],"name":r["name"],"unit":r["unit"],"ordered":r["qty"],"shipped":r["shippedQty"]})
            stores[diy]={"source_code":source,"orders":list(orders.values())}
        if output_format == FORMAT_V2:
            returns = _warehouse_returns(connection, wid)
            for branch in stores.values():
                branch["warehouse_returns"] = returns[branch["source_code"]]
    finally:
        connection.rollback()
    return {"format":output_format,"as_of":now.isoformat(),"products":products,"stores":stores},images


def main():
    command = os.environ.get("SSH_ORIGINAL_COMMAND")
    formats = {None: FORMAT_V2, "read-shelf-v1": FORMAT, "read-shelf-v2": FORMAT_V2}
    if command not in formats:
        raise ValueError("Unsupported command")
    now = datetime.now(timezone.utc)
    with sqlite3.connect(f"file:{APP}/prisma/dev.db?mode=ro",uri=True,timeout=7) as db:
        data, images = capture(db,now,formats[command])
    if images:
        out = subprocess.run(["/usr/bin/node",str(Path(__file__).with_name("thumbnails.cjs"))], input=json.dumps(images),
                             capture_output=True, text=True, cwd=APP,timeout=65,check=True)
        thumbnails = json.loads(out.stdout)
        for row in data["products"]:
            row["image"] = thumbnails.get(row["code"])
    validate_snapshot(data)
    receipt=json.dumps(data,ensure_ascii=False,separators=(",",":")).encode()
    if len(receipt)>MAX_BYTES:
        raise ValueError("Projection too large")
    sys.stdout.buffer.write(receipt)


if __name__=="__main__":
    main()
