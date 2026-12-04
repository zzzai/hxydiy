"""Source-to-DIY acceptance using the real supplier Prisma store and original routes.

Set HXY_PURCHASE_QA_SOURCE to an isolated source checkout prepared by
deploy/supply/checkout. Every run creates a fresh database and loopback transport.
"""

from datetime import UTC, datetime, timedelta
from decimal import Decimal
import importlib.util
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.api import manager_purchase, manager_supply, store_inventory, store_returns
from app.models.store_return import StoreReturnEvent
from app.models import Store
from app.models.manager_purchase import ManagerPurchaseRequest
from app.models.store_inventory import StoreStockEvent, StoreStockRule, StoreTrafficDay
from app.services import manager_purchase as checkout, manager_supply_snapshot
from test_member_followups import env, header


SUPPLY = "/api/v1/admin/v2/manager/supply"
PURCHASE = SUPPLY + "/purchases"
STOCK = SUPPLY + "/inventory"
REPO = Path(__file__).resolve().parents[2]
CODES = {1: "hxy-anyang-ziwei-001", 2: "hxy-anyang-huafu-002"}
SKU = "QA-SOAP"


# This wire/clock adapter drives original supplier controllers and fulfillment
# services. Only setup and fault injection are test code; no route fabricates a
# quote, order number, shipment, receipt or catalog. Control uses stdin only.
WIRE = r"""
  const server = createServer({
    key: readFileSync("transport.key"), cert: readFileSync("transport.crt"),
  }, async (req, res) => {
    try {
      if (req.url !== "/api/internal/diy-purchase" || req.method !== "POST") {
        res.writeHead(404).end(); return;
      }
      let text = "";
      for await (const chunk of req) text += chunk;
      const headers = new Headers();
      for (const [key, value] of Object.entries(req.headers)) {
        if (typeof value === "string") headers.set(key, value);
      }
      const action = JSON.parse(text).action;
      if (before[0] === action) {
        before.shift(); lost++; req.socket.destroy(); return;
      }
      const response = await checkout(new Request("https://127.0.0.1/api/internal/diy-purchase", {
        method: "POST", headers, body: text,
      }));
      const body = await response.text();
      const reply = JSON.parse(body); transactions.push([JSON.parse(text).action,response.status,reply.state,reply.error,reply.order_no,reply.total_milli,reply.source_status,reply.source_updated_at]);
      if (after[0] === action && response.ok) {
        after.shift(); lost++; req.socket.destroy(); return;
      }
      res.writeHead(response.status, {"Content-Type":"application/json"}).end(body);
    } catch { res.writeHead(503).end(); }
  });
  let before: string[] = [], after: string[] = []; let lost = 0; const transactions: unknown[] = [];
  await new Promise<void>(resolve => server.listen(0, "127.0.0.1", resolve));
  const port = (server.address() as AddressInfo).port;
  await writeFile("client.json", JSON.stringify({url: "https://127.0.0.1:"+port+"/api/internal/diy-purchase",
    ca_file: resolve("transport.crt"), tokens: Object.fromEntries(shops.map(s => [s.store.code,s.key]))}), {mode:0o600});

  async function drive(cmd: any) {
    if (cmd.verb === "lose") { before = cmd.before || []; after = cmd.actions || (cmd.action ? [cmd.action] : []); return {}; }
    if (cmd.verb === "transport") return {lost,transactions};
    if (cmd.verb === "summary") {
      return {orders: await prisma.order.count(), shipments: await prisma.shipment.count(),
        received: await prisma.shipment.count({where:{status:"RECEIVED"}})};
    }
    if (cmd.verb === "legacy") {
      const res = await submitOriginal(originalRequest(cmd.shop, "POST", {items:[{productId:soap.id,qty:cmd.quantity}]}));
      const out = await res.json();
      if (!out.order?.orderNo) throw new Error("Original checkout failed");
      return {number:out.order.orderNo};
    }
    const order = await prisma.order.findUniqueOrThrow({where:{orderNo:cmd.number}, include:{items:true}});
    if (cmd.verb === "order") {
      const response = await detailOriginal(originalRequest(cmd.shop), {params:Promise.resolve({id:order.id})});
      const result = await response.json();
      return {status:response.status, number:result.order?.orderNo, total:result.order?.totalAmount,
        price:result.order?.items?.[0]?.price, unit:result.order?.items?.[0]?.unit};
    }
    if (cmd.verb === "ship") {
      const backorder = await prisma.backorder.findFirst({where:{orderId:order.id,status:"OPEN"}});
      const pick = backorder ? await createReplenishmentPickList(backorder.id)
                             : (await ensurePickLists(order.id))[0];
      await savePicking(pick.id, Object.fromEntries(pick.items.map(i=>[i.id,cmd.quantity])));
      const result = await shipPickLists(order.id,[pick.id],{});
      return {shipment:result.shipment.id};
    }
    if (cmd.verb === "return") {
      const pick = await prisma.pickList.findFirstOrThrow({
        where: {orderId: order.id, shipmentId: cmd.shipment}, include: {items: true}
      });
      await returnPickList(pick.id, Object.fromEntries(pick.items.map(i => [i.id, cmd.quantity])), {});
      return {};
    }
    if (cmd.verb === "receive") {
      const response = await receiveOriginal(originalRequest(cmd.shop,"POST"), {params:Promise.resolve({id:order.id})});
      return {status:response.status, body:await response.json()};
    }
    throw new Error("Unknown fixture command");
  }
  const input = createInterface({ input:process.stdin, crlfDelay:Infinity });
  for await (const line of input) {
    const cmd = JSON.parse(line);
    let result;
    try { result = {ok:true,data:await drive(cmd)}; } catch(e) { result={ok:false,error:String(e)}; }
    const final = "command-"+cmd.seq+".json";
    await writeFile(final+".tmp",JSON.stringify(result));
    await rename(final+".tmp",final);
  }
  server.close();
}
run().catch(e=>{console.error(e);process.exitCode=1}).finally(()=>prisma.$disconnect());
"""


class Supplier:
    def __init__(self, path, process):
        self.path = path
        self.process = process
        self.sequence = 0

    def wait_file(self, name):
        path = self.path / name
        deadline = time.monotonic() + 35
        while not path.exists() and time.monotonic() < deadline:
            assert self.process.poll() is None, (self.path / "source.log").read_text()[-1000:]
            time.sleep(0.05)
        assert path.exists(), f"Supplier fixture did not return {name}"
        return path

    def run(self, verb, **kwargs):
        self.sequence += 1
        self.process.stdin.write(json.dumps({"seq": self.sequence, "verb": verb, **kwargs}) + "\n")
        self.process.stdin.flush()
        result = json.loads(self.wait_file(f"command-{self.sequence}.json").read_text())
        assert result["ok"], result.get("error")
        return result["data"]

    def refresh(self, snapshot, exporter):
        source_db = self.path / "checkout-test.db"
        with sqlite3.connect(f"file:{source_db}?mode=ro", uri=True) as db:
            payload, _ = exporter.capture(db, datetime.now(UTC))
        manager_supply_snapshot.validate_snapshot(payload)
        snapshot.write_text(json.dumps(payload))
        manager_supply._read.cache_clear()


@pytest.fixture
def source(monkeypatch):
    name = os.environ.get("HXY_PURCHASE_QA_SOURCE")
    if not name:
        pytest.skip("Real isolated supplier checkout requires HXY_PURCHASE_QA_SOURCE")
    template = Path(name).resolve()
    temporary_root = Path(tempfile.gettempdir()).resolve()
    assert template.parent == temporary_root and template.name.startswith("hxy-purchase-")
    assert not (template / ".env").exists()
    with tempfile.TemporaryDirectory(
        dir=temporary_root, prefix="hxy-purchase-branch-flow-"
    ) as temporary:
        path = Path(temporary)
        shutil.copytree(template / "src", path / "src")
        (path / "prisma").mkdir()
        shutil.copy(template / "prisma/schema.prisma", path / "prisma/schema.prisma")
        for name in ("package.json", "tsconfig.json"):
            shutil.copy(template / name, path / name)
        (path / "node_modules").symlink_to(template / "node_modules", target_is_directory=True)
        # Use the current checkout adapter with the original domain services of the source worktree.
        deploy = REPO / "deploy/supply/checkout"
        shutil.copytree(deploy / "src", path / "src", dirs_exist_ok=True)
        patch = deploy / "fulfillment.patch"
        if (
            patch.is_file()
            and "db: Prisma.TransactionClient = prisma"
            not in (path / "src/lib/fulfillment.ts").read_text()
        ):
            subprocess.run(
                ["patch", "--batch", "--forward", "-p1", "-i", str(patch)],
                cwd=path,
                check=True,
                capture_output=True,
            )
        source_test = (deploy / "test-source.ts").read_text()
        seed = source_test.split("  async function send(", 1)[0]
        assert "const originalRequest =" in seed
        prefix = (
            'import {createServer} from "node:https"; import {readFileSync} from "node:fs";\n'
            'import {createInterface} from "node:readline"; import {rename} from "node:fs/promises";\n'
            'import type {AddressInfo} from "node:net";\n'
            'import {createReplenishmentPickList, returnPickList} from "@/lib/fulfillment";\n'
        )
        (path / "source-wire.ts").write_text(prefix + seed + WIRE)
        variables = {
            "PATH": os.environ["PATH"],
            "HOME": str(path),
            "DATABASE_URL": "file:" + str(path / "checkout-test.db"),
            "LOCAL_MASTER": "true",
            "WECOM_ENABLED": "false",
            "KINGDEE_ENABLED": "false",
            "AUTH_SECRET": secrets.token_hex(32),
            "NODE_ENV": "test",
            "PRISMA_HIDE_UPDATE_MESSAGE": "1",
            "CHECKPOINT_DISABLE": "1",
        }
        cert = [
            "openssl",
            "req",
            "-newkey",
            "rsa:2048",
            "-x509",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            "transport.key",
            "-out",
            "transport.crt",
        ]
        subprocess.run(cert, cwd=path, check=True, capture_output=True, timeout=20)
        subprocess.run(
            [str(path / "node_modules/.bin/prisma"), "db", "push", "--skip-generate"],
            cwd=path,
            env=variables,
            check=True,
            capture_output=True,
            timeout=45,
        )
        with sqlite3.connect(path / "checkout-test.db") as db:
            installed = db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='DiyPurchaseReceipt'"
            ).fetchone()
            if not installed:
                db.executescript((deploy / "receipt.sql").read_text())
        with (path / "source.log").open("w") as log, subprocess.Popen(
            [str(path / "node_modules/.bin/tsx"), "source-wire.ts"],
            cwd=path,
            env=variables,
            stdin=subprocess.PIPE,
            stdout=log,
            stderr=log,
            text=True,
        ) as process:
            try:
                server = Supplier(path, process)
                config = server.wait_file("client.json")
                monkeypatch.setattr(checkout, "CREDENTIALS", config)
                # Never select a host's installed production gateway during this test.
                monkeypatch.setattr(checkout, "CHECKOUT_SOCKET", path / "no-live-gateway.sock")
                yield server
            finally:
                process.terminate()
                try:
                    process.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    process.kill()


@pytest.fixture
def flow(env, source, tmp_path, monkeypatch):
    client, sessions, _ = env
    client.app.include_router(manager_purchase.router, prefix="/api/v1")
    client.app.include_router(store_returns.router, prefix="/api/v1")
    client.app.include_router(store_inventory.router, prefix="/api/v1")
    client.app.include_router(manager_supply.router, prefix="/api/v1")
    tables = [
        model.__table__
        for model in (ManagerPurchaseRequest, StoreStockRule, StoreStockEvent, StoreTrafficDay, StoreReturnEvent)
    ]
    with sessions.begin() as db:
        Store.metadata.create_all(db.get_bind(), tables=tables)
        for branch, code in CODES.items():
            store = db.get(Store, branch)
            store.store_code = code
    snapshot = tmp_path / "shelf.json"
    monkeypatch.setattr(manager_supply, "SNAPSHOT", snapshot)
    monkeypatch.setitem(sys.modules, "hxy_shelf_contract", manager_supply_snapshot)
    spec = importlib.util.spec_from_file_location(
        "qa_shelf_export", REPO / "deploy/supply/export_shelf.py"
    )
    exporter = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(exporter)
    source.refresh(snapshot, exporter)
    return client, sessions, source, lambda: source.refresh(snapshot, exporter)


def submit(client, store, leaf, body):
    return client.post(leaf, headers=header(store), json=body)


def cart(client, store, quantity, *, key=None):
    key = key or str(uuid4())
    response = submit(
        client,
        store,
        PURCHASE + "/preview",
        {"store_id": store, "request_id": key, "items": [{"code": SKU, "qty": quantity}]},
    )
    assert response.status_code == 200, response.text
    row = response.json()
    assert row["status"] == "quoted", row
    return key, row["quote"]


def confirm(client, store, key, quote):
    response = submit(
        client,
        store,
        PURCHASE + "/" + key + "/confirm",
        {"store_id": store, "confirmed": True, "quote_id": quote["id"]},
    )
    assert response.status_code == 200, response.text
    return response.json()


def initialize_stock(client, store):
    day = datetime.now(manager_supply_snapshot.SHANGHAI).date()
    rule = {
        "store_id": store,
        "request_id": str(uuid4()),
        "sku": SKU,
        "area": "仓库",
        "basis": "manual",
        "stock_unit": "块",
        "purchase_unit": "盒",
        "pack_size": 4,
        "per_guest": 0,
        "safety": 8,
        "target": 20,
    }
    init = submit(client, store, STOCK + "/rules", rule)
    assert init.status_code == 200, init.text
    count = {
        "store_id": store,
        "request_id": str(uuid4()),
        "sku": SKU,
        "kind": "count",
        "day": str(day - timedelta(days=1)),
        "quantity": 7,
        "stock_unit": "块",
    }
    response = submit(client, store, STOCK + "/events", count)
    assert response.status_code == 200, response.text


def stock(client, store):
    response = client.get(STOCK, headers=header(store))
    assert response.status_code == 200, response.text
    return next(row for row in response.json()["rows"] if row["code"] == SKU)


def receipt(client, store, purchase, shipment, quantity, *, key=None, unit="盒", code=SKU):
    return submit(
        client,
        store,
        STOCK + "/receipts",
        {
            "store_id": store,
            "request_id": key or str(uuid4()),
            "purchase_id": purchase,
            "shipment_id": shipment,
            "lines": [{"code": code, "unit": unit, "quantity": quantity}],
        },
    )


def recorded(sessions, store):
    with sessions() as db:
        return db.scalar(
            select(func.count())
            .select_from(StoreStockEvent)
            .where(StoreStockEvent.store_id == store, StoreStockEvent.kind == "receipt")
        )


def test_both_store_prices_orders_scope_and_unknown_confirmation(flow):
    client, _, source, _ = flow
    key1, quote1 = cart(client, 1, 2)
    key2, quote2 = cart(client, 2, 2)
    assert quote1["lines"][0]["unit_price_milli"] == 4321
    assert quote2["lines"][0]["unit_price_milli"] == 5555
    assert (quote1["total_milli"], quote2["total_milli"]) == (8642, 11110)
    assert (quote1["lines"][0]["unit"], quote2["lines"][0]["unit"]) == ("盒", "盒")
    assert source.run("summary")["orders"] == 0
    changed_store = submit(
        client,
        2,
        PURCHASE + "/" + key1 + "/confirm",
        {"store_id": 1, "confirmed": True, "quote_id": quote1["id"]},
    )
    assert changed_store.status_code == 403
    assert client.get(PURCHASE + "/" + key1, headers=header(2)).status_code == 404
    assert (
        submit(
            client,
            11,
            PURCHASE + "/preview",
            {"store_id": 1, "request_id": str(uuid4()), "items": [{"code": SKU, "qty": 1}]},
        ).status_code
        == 403
    )

    source.run("lose", action="confirm")
    assert confirm(client, 1, key1, quote1)["status"] == "pending"
    remote = client.get(PURCHASE + "/" + key1, headers=header(1))
    assert remote.status_code == 200 and remote.json()["status"] == "ordered", (
        remote.text,
        source.run("transport"),
    )
    number1 = remote.json()["receipt"]["order_no"]
    assert confirm(client, 1, key1, quote1)["receipt"]["order_no"] == number1
    number2 = confirm(client, 2, key2, quote2)["receipt"]["order_no"]
    assert number2 != number1 and source.run("summary")["orders"] == 2
    assert source.run("transport")["lost"] == 1
    for shop, number, quote in [(0, number1, quote1), (1, number2, quote2)]:
        original = source.run("order", shop=shop, number=number)
        assert original == {
            "status": 200,
            "number": number,
            "total": quote["total_milli"],
            "price": quote["lines"][0]["unit_price_milli"],
            "unit": "盒",
        }
        assert source.run("order", shop=1 - shop, number=number)["status"] == 404


def test_real_split_receipts_restore_after_interruption_and_do_not_cross_stores(flow):
    client, sessions, source, refresh = flow
    for shop in (1, 2):
        initialize_stock(client, shop)
        assert Decimal(stock(client, shop)["estimate"]) == 7
    key, quote = cart(client, 1, 5)
    number = confirm(client, 1, key, quote)["receipt"]["order_no"]
    original = source.run("ship", number=number, quantity=2)["shipment"]
    refresh()
    assert recorded(sessions, 1) == 0 and Decimal(stock(client, 1)["estimate"]) == 7
    assert receipt(client, 2, key, original, 2).status_code in (403, 404)
    for discrepancy in (
        {"quantity": 1},
        {"quantity": 2, "unit": "袋"},
        {"quantity": 2, "code": "QA-OTHER"},
    ):
        mismatch = receipt(client, 1, key, original, **discrepancy)
        if mismatch.status_code == 200:
            assert mismatch.json()["state"] == "quantity_mismatch", mismatch.text
        else:
            assert mismatch.status_code in (409, 422), mismatch.text
        assert recorded(sessions, 1) == 0 and source.run("summary")["received"] == 0

    # Drop the actual success response after the original supplier signs receipt.
    # Reusing the original batch and decision must recover the state without double stock.
    move = str(uuid4())
    source.run("lose", action="receive")
    first = receipt(client, 1, key, original, 2, key=move)
    assert first.status_code in (200, 409, 502, 503, 504), first.text
    recovered = receipt(client, 1, key, original, 2, key=move)
    assert recovered.status_code == 200 and recovered.json()["state"] in {
        "stocked",
        "already_stocked",
    }, recovered.text
    again = receipt(client, 1, key, original, 2)
    assert again.status_code == 200 and again.json()["state"] == "already_stocked", again.text
    assert recorded(sessions, 1) == 1 and Decimal(stock(client, 1)["estimate"]) == 15
    assert Decimal(stock(client, 2)["estimate"]) == 7 and source.run("summary")["received"] == 1

    assert source.run("transport")["lost"] == 1
    second = source.run("ship", number=number, quantity=3)["shipment"]
    assert original != second
    refresh()
    assert Decimal(stock(client, 1)["estimate"]) == 15
    assert source.run("receive", shop=0, number=number)["status"] == 200
    second_receipt = receipt(client, 1, key, second, 3)
    assert second_receipt.status_code == 200, second_receipt.text
    assert (
        second_receipt.json()["shipment_id"] == second
        and second_receipt.json()["order_number"] == number
    )
    assert second_receipt.json()["state"] == "stocked"
    assert recorded(sessions, 1) == 2 and Decimal(stock(client, 1)["estimate"]) == 27
    assert source.run("summary") == {"orders": 1, "shipments": 2, "received": 2}


def test_old_received_order_cannot_be_rebooked_after_initial_count(flow):
    client, sessions, source, refresh = flow
    old = source.run("legacy", shop=0, quantity=2)["number"]
    shipment = source.run("ship", number=old, quantity=2)["shipment"]
    assert source.run("receive", shop=0, number=old)["status"] == 200
    refresh()
    initialize_stock(client, 1)
    assert Decimal(stock(client, 1)["estimate"]) == 7
    key, quote = cart(client, 1, 2)
    confirm(client, 1, key, quote)
    wrong = receipt(client, 1, key, shipment, 2)
    assert wrong.status_code in (404, 409, 422), wrong.text
    invented = receipt(client, 1, str(uuid4()), shipment, 2)
    assert invented.status_code == 404, invented.text
    day = str(datetime.now(manager_supply_snapshot.SHANGHAI).date())
    manual = submit(
        client,
        1,
        STOCK + "/events",
        {
            "store_id": 1,
            "request_id": str(uuid4()),
            "kind": "receipt",
            "order": old,
            "sku": SKU,
            "stock_unit": "盒",
            "quantity": 2,
            "day": day,
        },
    )
    assert manual.status_code in (409, 422), manual.text
    assert recorded(sessions, 1) == 0 and Decimal(stock(client, 1)["estimate"]) == 7
    assert source.run("summary")["received"] == 1


def test_two_concurrent_receipts_in_huafu_record_one_source_shipment(flow):
    """Distinct manager confirmations contend on one source shipment and SKU."""
    from concurrent.futures import ThreadPoolExecutor

    client, sessions, source, refresh = flow
    if sessions.kw["bind"].dialect.name != "postgresql":
        pytest.skip("This race requires PostgreSQL row locking")
    for store in (1, 2):
        initialize_stock(client, store)
    purchase, quote = cart(client, 2, 3)
    number = confirm(client, 2, purchase, quote)["receipt"]["order_no"]
    shipment = source.run("ship", number=number, quantity=3)["shipment"]
    refresh()
    # External receipt on the original store app, then two local workers converge.
    assert source.run("receive", shop=1, number=number)["status"] == 200
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(receipt, client, 2, purchase, shipment, 3) for _ in range(2)]
        replies = [future.result(30) for future in futures]
    assert [r.status_code for r in replies] == [200, 200], [r.text for r in replies]
    assert sorted(r.json()["state"] for r in replies) == ["already_stocked", "stocked"]
    assert recorded(sessions, 2) == 1 and recorded(sessions, 1) == 0
    assert Decimal(stock(client, 2)["estimate"]) == 19 and Decimal(stock(client, 1)["estimate"]) == 7
    assert source.run("summary") == {"orders": 1, "shipments": 1, "received": 1}


def test_new_order_already_in_physical_count_keeps_counted_balance(flow):
    client, sessions, source, refresh = flow
    initialize_stock(client, 2)
    purchase, quote = cart(client, 2, 3)
    number = confirm(client, 2, purchase, quote)["receipt"]["order_no"]
    shipment = source.run("ship", number=number, quantity=3)["shipment"]
    assert source.run("receive", shop=1, number=number)["status"] == 200
    refresh()
    # The manager counts all 19 pieces after the source approved receipt.
    count = {
        "store_id": 2,
        "request_id": str(uuid4()),
        "sku": SKU,
        "kind": "count",
        "previous_count_id": stock(client, 2)["count_id"],
        "quantity": 19,
        "stock_unit": "块",
        "day": str(datetime.now(manager_supply_snapshot.SHANGHAI).date()),
    }
    saved = submit(client, 2, STOCK + "/events", count)
    assert saved.status_code == 200, saved.text
    for _ in range(2):
        proof = receipt(client, 2, purchase, shipment, 3)
        assert proof.status_code == 200, proof.text
        result = proof.json()
        assert result["state"] == "included_in_count"
        assert result["covered_lines"] == [SKU] and result["stocked_lines"] == []
    with sessions() as db:
        covered = db.scalars(
            select(StoreStockEvent).where(
                StoreStockEvent.kind == "covered", StoreStockEvent.source_shipment == shipment
            )
        ).all()
        assert len(covered) == 1 and covered[0].source_received_at is not None
        assert covered[0].source_order == number and covered[0].store_id == 2
    assert recorded(sessions, 2) == 0 and Decimal(stock(client, 2)["estimate"]) == 19


@pytest.mark.parametrize("signed", [True, False], ids=["signed-response-lost", "unsigned-request-lost"])
def test_daily_recovery_only_posts_existing_physical_decision_and_source_signature(flow, signed):
    from scripts.manager_stock_daily import recover_receipts

    client, sessions, source, refresh = flow
    initialize_stock(client, 2)
    purchase, quote = cart(client, 2, 3)
    number = confirm(client, 2, purchase, quote)["receipt"]["order_no"]
    shipment = source.run("ship", number=number, quantity=3)["shipment"]
    refresh()
    assert recover_receipts(sessions, 2) == {}
    if signed:
        # Lose both the successful supplier write reply and the subsequent lookup reply.
        source.run("lose", actions=["receive", "order_lookup"])
    else:
        # The write never reaches the source; the worker must never invent its signature.
        source.run("lose", before=["receive"])
    first = receipt(client, 2, purchase, shipment, 3)
    assert first.status_code == (503 if signed else 409), first.text
    assert recorded(sessions, 2) == 0 and Decimal(stock(client, 2)["estimate"]) == 7
    assert source.run("summary")["received"] == int(signed)
    assert source.run("transport")["lost"] == (2 if signed else 1)
    assert recover_receipts(sessions, 1) == {}
    traffic = source.run("transport")["transactions"]
    writes_before = sum(row[0] == "receive" for row in traffic)
    if not signed:
        assert recover_receipts(sessions, 2) == {"awaiting_source": 1}
        assert recorded(sessions, 2) == 0 and source.run("summary")["received"] == 0
        assert source.run("receive", shop=1, number=number)["status"] == 200
    assert recover_receipts(sessions, 2) == {"stocked": 1}
    assert recover_receipts(sessions, 2) == {}
    assert sum(row[0] == "receive" for row in source.run("transport")["transactions"]) == writes_before
    assert recorded(sessions, 2) == 1 and Decimal(stock(client, 2)["estimate"]) == 19


@pytest.mark.parametrize("shop", [1, 2], ids=["ziwei", "huafu"])
def test_physical_return_and_two_original_warehouse_receipts(flow, shop):
    from scripts.manager_stock_daily import run_store

    client, sessions, source, refresh = flow
    initialize_stock(client, shop)
    key, quote = cart(client, shop, 4)
    order = confirm(client, shop, key, quote)["receipt"]["order_no"]
    shipment = source.run("ship", number=order, quantity=4)["shipment"]
    refresh()
    assert receipt(client, shop, key, shipment, 4).json()["state"] == "stocked"
    path = PURCHASE + "/" + key + "/returns"
    get = lambda: client.get(path, headers=header(shop))
    other = 3 - shop
    assert client.get(path, headers=header(other)).status_code == 404
    assert client.get(path, headers=header(11)).status_code == 403
    assert client.get(path + "?store_id=2", headers=header(shop)).status_code == 422
    assert get().json()["source_ready"] is True
    payload = dict(request_id=str(uuid4()), store_id=shop, shipment_id=shipment, code=SKU, unit="盒", packs="3")
    post = lambda body: client.post(path, headers=header(shop), json=body)
    assert post({**payload, "store_id": other}).status_code == 403
    assert post({**payload, "unit": "瓶"}).status_code == 409
    assert post({**payload, "packs": "4.0001"}).status_code == 409
    assert post({**payload, "packs": "0.00001"}).status_code == 422
    assert post(payload).json()["state"] == "recorded"
    assert post(payload).json()["state"] == "already_recorded"
    assert post({**payload, "packs": "1"}).status_code == 409
    assert Decimal(stock(client, shop)["estimate"]) == 11
    for quantity, waiting, accepted in ((1, "2", "1"), (2, "0", "3")):
        source.run("return", number=order, shipment=shipment, quantity=quantity)
        refresh()
        line = get().json()["shipments"][0]["lines"][0]
        assert (line["handed_packs"], line["warehouse_packs"], line["in_transit_packs"],
                line["remaining_packs"]) == ("3", accepted, waiting, "1")
        assert all(e["document"] for e in line["events"] if e["kind"] == "warehouse")
        assert Decimal(stock(client, shop)["estimate"]) == 11
        with sessions() as db:
            old_rows = db.scalar(select(func.count()).select_from(StoreReturnEvent))
        assert old_rows == (1 if quantity == 1 else 2)
        run_store(sessions, shop, recover=True)
        run_store(sessions, shop, recover=True)
        with sessions() as db:
            assert db.scalar(select(func.count()).select_from(StoreReturnEvent)) == old_rows + 1
            assert db.scalar(select(func.count()).select_from(StoreReturnEvent)
                             .where(StoreReturnEvent.store_id == other)) == 0
    assert post(payload).json()["state"] == "already_recorded"
    assert Decimal(stock(client, shop)["returned"]) == 12
