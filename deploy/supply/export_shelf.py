#!/usr/bin/python3
"""Produce the restricted HXY catalogue and each branch's own order receipts."""
import json
import os
import re
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from hxy_shelf_contract import FORMAT, MAX_BYTES, STORE_MAP, validate_snapshot

APP = Path("/opt/hxydhjxc")
WAREHOUSE = ("001", "荷小悦仓")
IMAGE_PATH = re.compile(r"/api/uploads/products/([A-Za-z0-9_-]+\.(?:jpe?g|webp|png))", re.I)


def iso_millis(value):
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value / 1000, tz=timezone.utc).isoformat()
    raise ValueError("Unknown upstream time representation")


def capture(connection, now):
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
    finally:
        connection.rollback()
    return {"format":FORMAT,"as_of":now.isoformat(),"products":products,"stores":stores},images


def main():
    if os.environ.get("SSH_ORIGINAL_COMMAND") not in (None,"read-shelf-v1"):
        raise ValueError("Unsupported command")
    now = datetime.now(timezone.utc)
    with sqlite3.connect(f"file:{APP}/prisma/dev.db?mode=ro",uri=True,timeout=7) as db:
        data, images = capture(db,now)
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
