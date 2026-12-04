"""Exercise the warehouse return projection using synthetic versions of the supplier's tables."""
import copy
import importlib.util
import json
import os
import sqlite3
import subprocess
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.api import manager_supply
from app.models import Store
from app.services import manager_supply_snapshot as contract
from test_member_followups import env, header


REPO = Path(__file__).resolve().parents[2]
DAY = datetime(2024, 1, 9, 5, 3, 7, 125000, tzinfo=UTC)
MILLIS = int(DAY.timestamp() * 1000)
SCHEMA = """
CREATE TABLE Warehouse(id TEXT PRIMARY KEY,code TEXT UNIQUE,name TEXT);
CREATE TABLE Store(id TEXT PRIMARY KEY,code TEXT UNIQUE,name TEXT,status TEXT);
CREATE TABLE Category(id TEXT PRIMARY KEY,name TEXT);
CREATE TABLE Product(id TEXT PRIMARY KEY,code TEXT UNIQUE,name TEXT,spec TEXT,unit TEXT,
                     imageUrl TEXT,categoryId TEXT,warehouseId TEXT,status TEXT,sort INTEGER);
CREATE TABLE "Order"(id TEXT PRIMARY KEY,orderNo TEXT UNIQUE,storeId TEXT,status TEXT,updatedAt INTEGER);
CREATE TABLE OrderItem(id TEXT PRIMARY KEY,orderId TEXT,productId TEXT,warehouseId TEXT,
                       code TEXT,name TEXT,unit TEXT,qty REAL,shippedQty REAL);
CREATE TABLE DiyPurchaseReceipt(storeCode TEXT,requestId TEXT,receipt TEXT,PRIMARY KEY(storeCode,requestId));
CREATE TABLE PickList(id TEXT PRIMARY KEY,orderId TEXT,warehouseId TEXT,shipmentId TEXT,status TEXT,stockDocId TEXT);
CREATE TABLE PickListItem(id TEXT PRIMARY KEY,pickListId TEXT,orderItemId TEXT,productId TEXT,
                          code TEXT,unit TEXT,pickedQty REAL);
CREATE TABLE Shipment(id TEXT PRIMARY KEY,orderId TEXT,status TEXT);
CREATE TABLE StockDoc(id TEXT PRIMARY KEY,docNo TEXT UNIQUE,type TEXT,status TEXT,docDate INTEGER,
                      createdAt INTEGER,supplierId TEXT,storeId TEXT,orderId TEXT,pickListId TEXT,shipmentId TEXT);
CREATE TABLE StockDocLine(id TEXT PRIMARY KEY,docId TEXT,productId TEXT,code TEXT,unit TEXT,qty REAL,batchNo TEXT);
"""


@pytest.fixture
def scripts(monkeypatch):
    monkeypatch.setitem(sys.modules, "hxy_shelf_contract", contract)

    def load(name):
        spec = importlib.util.spec_from_file_location(name, REPO / "deploy" / "supply" / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module

    return load("export_shelf"), load("pull_shelf")


@pytest.fixture
def db():
    source = sqlite3.connect(":memory:")
    source.executescript(SCHEMA)
    source.executemany("INSERT INTO Warehouse VALUES (?,?,?)",
                       [("home", "001", "荷小悦仓"), ("other", "002", "其他仓")])
    source.executemany("INSERT INTO Store VALUES (?,?,?, 'ACTIVE')",
                       [(code, code, name) for code, name in contract.STORE_MAP.values()] +
                       [("third", "KH-003", "其他店")])
    for code, warehouse in [("tea", "home"), ("outside", "other")]:
        source.execute("INSERT INTO Product VALUES (?,?,?,NULL,'袋',NULL,NULL,?,'ACTIVE',1)",
                       (code, code, code, warehouse))
    source.commit()
    try:
        yield source
    finally:
        source.close()


def order(db, key, shop="KH-001", *, claim=True, warehouse="home"):
    number = "order-" + key
    db.execute('INSERT INTO "Order" VALUES (?,?,?,\'COMPLETED\',?)', (key, number, shop, MILLIS))
    if claim:
        receipt = json.dumps({"state": "ordered", "order_no": number})
        db.execute("INSERT INTO DiyPurchaseReceipt VALUES (?,?,?)", (shop, key, receipt))
    code = "tea" if warehouse == "home" else "outside"
    db.execute("INSERT INTO OrderItem VALUES (?,?,?,?,?,?,'袋',10,10)",
               ("item-" + key, key, code, warehouse, code, code))
    return key


def shipment(db, key, original, shop="KH-001", *, warehouse="home"):
    db.execute("INSERT INTO Shipment VALUES (?,?,'RECEIVED')", (key, original))
    pick, sale = "pick-" + key, "sale-" + key
    db.execute("INSERT INTO PickList VALUES (?,?,?,?,'SHIPPED',?)", (pick, original, warehouse, key, sale))
    code = "tea" if warehouse == "home" else "outside"
    db.execute("INSERT INTO PickListItem VALUES (?,?,?,?,?,'袋',5)", (pick, pick, "item-" + original, code, code))
    db.execute("INSERT INTO StockDoc VALUES (?,?, 'SALES_OUT','DONE',?,?,NULL,?,?,?,?)",
               (sale, "XS-" + key, MILLIS, MILLIS, shop, original, pick, key))
    for batch in ("A", "B"):
        db.execute("INSERT INTO StockDocLine VALUES (?,?,?,?,'袋',2.5,?)", (sale + batch, sale, code, code, batch))
    return key


def stock_doc(db, key, original, batch, shop="KH-001", *, lines=(("tea",1,"A"),),
              kind="CUSTOMER_RETURN", status="DONE"):
    db.execute("INSERT INTO StockDoc VALUES (?,?,?,?,?,?,NULL,?,?,?,?)",
               (key, "TH-" + key, kind, status, MILLIS, MILLIS + 500, shop, original, "pick-" + batch, batch))
    for idx, (product, qty, lot) in enumerate(lines):
        db.execute("INSERT INTO StockDocLine VALUES (?,?,?,?,'袋',?,?)",
                   (key + str(idx), key, product, product, qty, lot))


def collect(db, scripts, *, version=None):
    db.commit()
    now = datetime.now(UTC)
    snapshot, _ = scripts[0].capture(db, now, version or contract.FORMAT_V2)
    return contract.validate_snapshot(snapshot)


def history(data, shop):
    return next(row["warehouse_returns"] for row in data["stores"].values() if row["source_code"] == shop)


def test_projection_scopes_order_pick_shipment_products_and_keeps_closed_history(db, scripts):
    order(db, "one")
    shipment(db, "split-1", "one")
    shipment(db, "split-2", "one")
    stock_doc(db, "shared", "one", "split-1", lines=(("tea",0.1,"A"), ("tea",0.19999999999999998,"B")))
    stock_doc(db, "whole", "one", "split-2", lines=(("tea",1.5,"A"), ("tea",1.5,"B")))
    order(db, "two", "KH-002")
    shipment(db, "batch-2", "two", "KH-002")
    stock_doc(db, "second", "two", "batch-2", "KH-002")
    order(db, "outside", warehouse="other")
    shipment(db, "outside-batch", "outside", warehouse="other")
    stock_doc(db, "outside-return", "outside", "outside-batch", lines=(("outside",1,"A"),))
    for key, shop in (("legacy", "KH-001"), ("foreign", "third")):
        order(db, key, shop, claim=False)
        shipment(db, key, key, shop)
        stock_doc(db, key, key, key, shop)
    stock_doc(db, "supplier", "one", "split-1", kind="SUPPLIER_RETURN")
    stock_doc(db, "cancelled", "one", "split-1", status="CANCELLED")
    data = collect(db, scripts)
    assert data["format"] == contract.FORMAT_V2
    assert all(row["orders"] == [] for row in data["stores"].values())  # Older than the legacy order window.
    assert history(data, "KH-001") == [
        {"id":"shared", "number":"TH-shared", "order":"order-one", "shipment":"split-1",
         "recorded_at":DAY.isoformat(), "lines":[{"code":"tea", "unit":"袋", "packs":"0.3"}]},
        {"id":"whole", "number":"TH-whole", "order":"order-one", "shipment":"split-2",
         "recorded_at":DAY.isoformat(), "lines":[{"code":"tea", "unit":"袋", "packs":"3"}]},
    ]
    assert [d["number"] for d in history(data, "KH-002")] == ["TH-second"]


@pytest.mark.parametrize("mutation", [
    "UPDATE StockDoc SET storeId='KH-002' WHERE id='ret'",
    "UPDATE StockDoc SET orderId='unknown' WHERE id='ret'",
    "UPDATE StockDoc SET shipmentId=NULL WHERE id='ret'",
    "UPDATE StockDoc SET pickListId=NULL WHERE id='ret'",
    "UPDATE StockDoc SET supplierId='wrong' WHERE id='ret'",
    "UPDATE StockDoc SET docDate='invalid' WHERE id='ret'",
    "UPDATE Shipment SET orderId='other' WHERE id='batch'",
    "UPDATE PickList SET status='PENDING'",
    "UPDATE PickList SET warehouseId='other'",
    "UPDATE StockDoc SET status='VOID' WHERE type='SALES_OUT'",
    "UPDATE StockDocLine SET code='wrong' WHERE docId='ret'",
    "UPDATE StockDocLine SET unit='盒' WHERE docId='ret'",
    "UPDATE StockDocLine SET batchNo='wrong' WHERE docId='ret'",
    "UPDATE PickListItem SET orderItemId='wrong'",
    "UPDATE StockDocLine SET qty=-1 WHERE docId='ret'",
    "UPDATE StockDocLine SET qty=0.001 WHERE docId='ret'",
    "UPDATE StockDocLine SET qty=5.01 WHERE docId='ret'",
    "DELETE FROM StockDocLine WHERE docId='ret'",
    "UPDATE DiyPurchaseReceipt SET storeCode='KH-002'",
    "UPDATE DiyPurchaseReceipt SET storeCode='KH-003'",
    """UPDATE DiyPurchaseReceipt SET receipt='{"state":"ordered","order_no":"missing"}'""",
    "UPDATE DiyPurchaseReceipt SET receipt='invalid'",
])
def test_inconsistent_confirmed_return_cannot_become_empty_history(db, scripts, mutation):
    order(db, "one")
    shipment(db, "batch", "one")
    stock_doc(db, "ret", "one", "batch")
    db.execute(mutation)
    with pytest.raises((ValueError, sqlite3.DatabaseError)):
        collect(db, scripts)


def test_legacy_command_remains_usable_without_return_projection(db, scripts):
    db.execute("DROP TABLE DiyPurchaseReceipt")
    old = collect(db, scripts, version=contract.FORMAT)
    assert old["format"] == "hxy.manager.supply/1"
    assert all(set(row) == {"orders", "source_code"} for row in old["stores"].values())
    with pytest.raises(sqlite3.OperationalError):
        collect(db, scripts)


@pytest.mark.parametrize("packs", [0, "0", "01", "1.00", "1.20", ".2", "-1", "1e2", "0.001", "NaN"])
def test_reader_rejects_noncanonical_or_nonpositive_packs(db, scripts, packs):
    order(db, "one")
    shipment(db, "batch", "one")
    stock_doc(db, "ret", "one", "batch")
    data = collect(db, scripts)
    history(data, "KH-001")[0]["lines"][0]["packs"] = packs
    with pytest.raises(ValueError):
        contract.validate_snapshot(data)


def test_reader_rejects_missing_history_duplicate_documents_and_lines(db, scripts):
    order(db, "one")
    shipment(db, "batch", "one")
    stock_doc(db, "ret", "one", "batch")
    data = collect(db, scripts)
    doc = history(data, "KH-001")[0]
    history(data, "KH-002").append(copy.deepcopy(doc))
    with pytest.raises(ValueError):
        contract.validate_snapshot(data)
    history(data, "KH-002").clear()
    doc["lines"].append(copy.deepcopy(doc["lines"][0]))
    with pytest.raises(ValueError):
        contract.validate_snapshot(data)
    doc["lines"].pop()
    doc["recorded_at"] = datetime(2100,1,1,tzinfo=UTC).isoformat()
    with pytest.raises(ValueError):
        contract.validate_snapshot(data)
    doc["recorded_at"] = DAY.isoformat()
    del data["stores"][next(iter(data["stores"]))]["warehouse_returns"]
    with pytest.raises(ValueError):
        contract.validate_snapshot(data)


def test_manager_route_returns_only_own_full_fresh_history(db, scripts, env, monkeypatch, tmp_path):
    client, sessions, _ = env
    client.app.include_router(manager_supply.router, prefix="/api/v1")
    path = tmp_path / "shelf.json"
    monkeypatch.setattr(manager_supply, "SNAPSHOT", path)
    with sessions.begin() as session:
        for idx, store_code in enumerate(contract.STORE_MAP, 1):
            session.get(Store, idx).store_code = store_code
    url = "/api/v1/admin/v2/manager/supply/shelf"

    def fetch(shop=1, query=""):
        response = client.get(url + query, headers=header(shop))
        assert response.status_code == 200
        return response.json()

    assert fetch()["warehouse_returns"] is None
    order(db, "original")
    shipment(db, "s1", "original")
    stock_doc(db, "r1", "original", "s1")
    data = collect(db, scripts)
    path.write_text(json.dumps(data))
    assert [r["id"] for r in fetch()["warehouse_returns"]] == ["r1"]
    assert fetch(2)["warehouse_returns"] == []
    assert fetch(query="?summary=true")["warehouse_returns"] is None
    data["as_of"] = (datetime.now(UTC) - timedelta(days=2)).isoformat()
    path.write_text(json.dumps(data))
    assert fetch()["stale"] and fetch()["warehouse_returns"] is None
    path.write_text(json.dumps(collect(db, scripts, version=contract.FORMAT)))
    historical = fetch()
    assert historical["available"] and historical["warehouse_returns"] is None
    path.write_text("invalid")
    assert fetch()["warehouse_returns"] is None



def test_export_command_serves_requested_version_and_rejects_other_input(db, scripts, tmp_path, monkeypatch, capsysbinary):
    source = tmp_path / "prisma"
    source.mkdir()
    db.commit()
    with sqlite3.connect(source / "dev.db") as target:
        db.backup(target)
    exporter, _ = scripts
    monkeypatch.setattr(exporter, "APP", tmp_path)
    for command, expected in (("read-shelf-v1", contract.FORMAT), ("read-shelf-v2", contract.FORMAT_V2)):
        monkeypatch.setenv("SSH_ORIGINAL_COMMAND", command)
        exporter.main()
        payload = contract.validate_snapshot(json.loads(capsysbinary.readouterr().out))
        assert payload["format"] == expected
        for branch in payload["stores"].values():
            assert ("warehouse_returns" in branch) == (expected == contract.FORMAT_V2)
    monkeypatch.setenv("SSH_ORIGINAL_COMMAND", "read-shelf-v2 KH-002")
    with pytest.raises(ValueError, match="Unsupported command"):
        exporter.main()
    assert capsysbinary.readouterr().out == b""


def test_puller_explicitly_negotiates_v2_and_retains_last_good_file(db, scripts, tmp_path, monkeypatch):
    _, puller = scripts
    monkeypatch.setattr(puller, "STATE", tmp_path)
    target = tmp_path / "shelf.json"
    v1 = collect(db, scripts, version=contract.FORMAT)
    target.write_bytes(json.dumps(v1).encode())
    v2 = collect(db, scripts)
    original = target.read_bytes()
    incoming = v1

    def receive(argv, stdout, **kwargs):
        assert argv[-1] == "read-shelf-v2"
        if incoming is None:
            raise subprocess.CalledProcessError(1, argv)
        stdout.write(json.dumps(incoming).encode())

    monkeypatch.setattr(puller.subprocess, "run", receive)
    old_mask = os.umask(0o027)
    try:
        for incoming in (v1, {"format": "invalid"}, None):
            with pytest.raises((ValueError, subprocess.CalledProcessError)):
                puller.main()
            assert target.read_bytes() == original and not list(tmp_path.glob(".incoming-*"))
        incoming = v2
        puller.main(verify_only=True)
        assert target.read_bytes() == original and not list(tmp_path.glob(".incoming-*"))
        puller.main()
        assert json.loads(target.read_bytes()) == v2
        incoming = None
        puller.main()  # The daily receiver reuses a fresh complete V2.
        target.write_bytes(b"broken previous snapshot")
        incoming = v2
        puller.main()
        assert json.loads(target.read_bytes()) == v2
        later = copy.deepcopy(v1)
        later["as_of"] = (datetime.now(UTC) + timedelta(seconds=10)).isoformat()
        target.write_bytes(json.dumps(later).encode())
        with pytest.raises(ValueError, match="Older snapshot"):
            puller.main()
        assert json.loads(target.read_bytes()) == later
    finally:
        os.umask(old_mask)
