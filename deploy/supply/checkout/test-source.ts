import assert from "node:assert/strict";
import { createHash, randomBytes, randomUUID } from "node:crypto";
import { writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import { resolve, sep } from "node:path";
import { prisma } from "@/lib/db";
import { signSessionToken } from "@/lib/auth";
import { createReplenishmentPickList, ensurePickLists, finalizeOrderIfReady, receiveShipment, savePicking, shipPickLists } from "@/lib/fulfillment";
import { GET as listOriginal, POST as submitOriginal } from "@/app/api/mini/orders/route";
import { GET as detailOriginal } from "@/app/api/mini/orders/[id]/route";
import { POST as receiveOriginal } from "@/app/api/mini/orders/[id]/receipt/route";
import { POST as checkout } from "@/app/api/internal/diy-purchase/route";

async function run() {
  const file = process.env.DATABASE_URL?.replace(/^file:/, "");
  assert.ok(file && resolve(file).startsWith(resolve(tmpdir(), "hxy-purchase-") + "") &&
    resolve(file).endsWith(sep + "checkout-test.db"), "An isolated temporary checkout-test.db is required");
  assert.equal(process.env.LOCAL_MASTER, "true");
  assert.equal(process.env.WECOM_ENABLED, "false");
  assert.equal(process.env.KINGDEE_ENABLED, "false");
  assert.equal(await prisma.order.count(), 0, "A fresh synthetic database is required");
  const W = await prisma.warehouse.create({ data: { code: "001", name: "荷小悦仓", isDefault: true } });
  const other = await prisma.warehouse.create({ data: { code: "009", name: "合成其他仓" } });
  const soap = await prisma.product.create({ data: { code: "QA-SOAP", name: "合成香皂", unit: "盒", basePrice: 5555, warehouseId: W.id } });
  await prisma.product.create({ data: { code: "QA-OTHER", name: "合成异仓商品", unit: "件", warehouseId: other.id } });
  await prisma.inventory.create({ data: { productId: soap.id, warehouseId: W.id, qty: 90 } });
  const shops = await Promise.all([["KH-001", "紫薇壹号店"], ["KH-002", "华富世家店"]].map(async ([code, name]) => {
    const store = await prisma.store.create({ data: { code, name } });
    const user = await prisma.user.create({ data: { name: "合成采购人", storeId: store.id, role: "STORE" } });
    return { store, user, key: randomBytes(32).toString("base64url"), jwt: await signSessionToken({
      userId: user.id, role: "STORE", name: user.name, storeId: store.id, storeName: store.name,
    }) };
  }));
  await prisma.storePrice.create({ data: { productId: soap.id, storeId: shops[0].store.id, price: 4321 } });
  const creds = resolve(file!, "../test-source-credentials.json");
  await writeFile(creds, JSON.stringify(Object.fromEntries(shops.map(s => [s.store.code,
    { user_id: s.user.id, sha256: createHash("sha256").update(s.key).digest("hex") }]))), { mode: 0o600 });
  process.env.HXY_DIY_PURCHASE_CREDENTIALS = creds;

  const cart = [{ code: soap.code, qty: 1.25 }];
  const originalRequest = (i: number, method = "GET", body?: unknown) => new Request("https://synthetic.invalid/api/mini/orders", {
    method, headers: { authorization: "Bearer " + shops[i].jwt, "Content-Type": "application/json" },
    ...(body ? { body: JSON.stringify(body) } : {}),
  });
  async function send(i: number, request_id: string, action: string, extra: Record<string, unknown> = {}, auth?: string) {
    const resp = await checkout(new Request("https://synthetic.invalid/api/internal/diy-purchase", {
      method: "POST", headers: { authorization: "Bearer " + (auth ?? shops[i].key), "X-HXY-Store": shops[i].store.code },
      body: JSON.stringify({ action, request_id, store_code: shops[i].store.code, ...extra }),
    }));
    return { code: resp.status, data: await resp.json() };
  }

  const old = await (await submitOriginal(originalRequest(0, "POST", { items: [{ productId: soap.id, qty: 1.25 }] }))).json();
  assert.ok(old.order?.id);
  const oldOrder = () => prisma.order.findUniqueOrThrow({ where: { id: old.order.id }, include: { items: true } });
  const before = await oldOrder();
  const key = randomUUID();
  const quote = (await send(0, key, "preview", { items: cart })).data.quote;
  assert.equal(quote.lines[0].unit_price_milli, before.items[0].price);
  assert.equal(quote.lines[0].unit, before.items[0].unit);
  assert.equal(quote.total_milli, before.totalAmount);
  const alternate = (await send(1, key, "preview", { items: cart })).data.quote;
  assert.equal(alternate.lines[0].unit_price_milli, 5555);
  assert.equal(await prisma.order.count(), 1);
  assert.equal((await send(0, key, "lookup")).data.state, "absent");
  assert.equal((await send(0, key, "preview", { items: [{ code: "QA-OTHER", qty: 1 }] })).code, 422);
  assert.equal((await send(0, key, "preview", { items: cart, store_code: "KH-002" })).code, 403);
  assert.equal((await send(1, key, "lookup", {}, shops[0].key)).code, 403);
  const submit = { items: cart, quote_id: quote.id };
  const submitted = await Promise.all(Array.from({ length: 4 }, () => send(0, key, "confirm", submit)));
  assert.ok(submitted.every(r => r.code === 200 && r.data.state === "ordered"), JSON.stringify(submitted));
  const number = submitted[0].data.order_no;
  assert.ok(submitted.every(r => r.data.order_no === number));
  assert.equal(await prisma.order.count(), 2);
  const order = await prisma.order.findUniqueOrThrow({ where: { orderNo: number }, include: { items: true } });
  assert.equal(order.userId, shops[0].user.id);
  assert.equal(order.status, "PENDING");
  assert.equal(order.totalAmount, before.totalAmount);
  assert.equal(order.items[0].unit, before.items[0].unit);
  assert.equal(order.items[0].price, before.items[0].price);
  assert.equal((await send(0, key, "confirm", { ...submit, items: [{ code: soap.code, qty: 2 }] })).code, 409);
  assert.equal((await send(1, key, "lookup")).data.state, "absent");
  const originalList = (await (await listOriginal(originalRequest(0))).json()).orders;
  assert.ok(originalList.some((r: { id: string; orderNo: string }) => r.orderNo === number && r.id === order.id));
  const ctx = { params: Promise.resolve({ id: order.id }) };
  const detail = (await (await detailOriginal(originalRequest(0), ctx)).json()).order;
  assert.equal(detail.orderNo, number);
  assert.equal(detail.items[0].qty, 1.25);
  assert.equal((await detailOriginal(originalRequest(1), ctx)).status, 404);
  const state = async () => {
    const { data } = await send(0, key, "lookup");
    assert.equal(data.order_no, number);
    return data.source_status;
  };
  assert.equal(await state(), "PENDING");
  const picks = await ensurePickLists(order.id);
  assert.equal(await state(), "CONFIRMED");
  await savePicking(picks[0].id, Object.fromEntries(picks[0].items.map(i => [i.id, i.orderedQty])));
  await shipPickLists(order.id, [picks[0].id], {});
  assert.equal(await state(), "SHIPPED");
  assert.equal((await receiveOriginal(originalRequest(0, "POST"), ctx)).status, 200);
  assert.equal(await state(), "RECEIVED");

  const altered = randomUUID();
  const was = (await send(0, altered, "preview", { items: cart })).data.quote;
  await prisma.storePrice.updateMany({ where: { productId: soap.id, storeId: shops[0].store.id }, data: { price: 6450 } });
  const repriced = await send(0, altered, "confirm", { items: cart, quote_id: was.id });
  assert.equal(repriced.data.state, "rejected");
  assert.equal((await send(0, altered, "lookup")).data.state, "rejected");
  assert.equal(await prisma.order.count(), 2);

  const fault = randomUUID();
  const fresh = (await send(0, fault, "preview", { items: cart })).data.quote;
  await prisma.$executeRawUnsafe('CREATE TRIGGER qa_abort_receipt BEFORE UPDATE ON "DiyPurchaseReceipt" BEGIN SELECT RAISE(ABORT, \'synthetic rollback\'); END');
  assert.equal((await send(0, fault, "confirm", { items: cart, quote_id: fresh.id })).code, 503);
  assert.equal(await prisma.order.count(), 2);
  assert.equal((await send(0, fault, "lookup")).data.state, "absent");
  await prisma.$executeRawUnsafe('DROP TRIGGER qa_abort_receipt');
  assert.deepEqual(await oldOrder(), before);
  const huafuKey = randomUUID();
  const huafuCart = [{ code: soap.code, qty: 3 }];
  const huafuQuote = (await send(1, huafuKey, "preview", { items: huafuCart })).data.quote;
  const huafuReceipt = (await send(1, huafuKey, "confirm", { items: huafuCart, quote_id: huafuQuote.id })).data;
  const hf = await prisma.order.findUniqueOrThrow({ where: { orderNo: huafuReceipt.order_no } });
  const hfPick = (await ensurePickLists(hf.id))[0];
  await savePicking(hfPick.id, { [hfPick.items[0].id]: 1 });
  await shipPickLists(hf.id, [hfPick.id], {});
  const project = async () => (await send(1, huafuKey, "order_lookup", { order_no: hf.orderNo })).data;
  let hfSnapshot = await project();
  assert.equal(hfSnapshot.source_status, "PARTIALLY_SHIPPED");
  const first = hfSnapshot.shipments[0];
  assert.equal(first.lines[0].shipped_qty, 1);
  const receive = (batch: string, qty: string) => send(1, huafuKey, "receive", { order_no: hf.orderNo, shipment_id: batch,
    lines: [{ code: soap.code, unit: soap.unit, quantity: qty }] });
  assert.equal((await receive(first.shipment_id, "0.5")).code, 409);
  assert.equal((await send(0, key, "order_lookup", { order_no: hf.orderNo })).code, 404);
  const race = await Promise.all([
    receive(first.shipment_id, "1"),
    receiveOriginal(originalRequest(1, "POST"), { params: Promise.resolve({ id: hf.id }) }),
  ]);
  hfSnapshot = await project();
  assert.equal(hfSnapshot.shipments[0].status, "RECEIVED", JSON.stringify(race));
  const firstTime = hfSnapshot.shipments[0].received_at;
  await receive(first.shipment_id, "1");
  await receiveShipment(first.shipment_id);
  assert.equal((await project()).shipments[0].received_at, firstTime);
  assert.equal((await project()).source_status, "PARTIALLY_SHIPPED");
  const back = await prisma.backorder.findFirstOrThrow({ where: { orderId: hf.id, status: "OPEN" } });
  const next = await createReplenishmentPickList(back.id);
  const picked = await prisma.pickList.findUniqueOrThrow({ where: { id: next.id }, include: { items: true } });
  await savePicking(next.id, { [picked.items[0].id]: 2 });
  await shipPickLists(hf.id, [next.id], {});
  const second = (await project()).shipments.find((s: { shipment_id: string }) => s.shipment_id !== first.shipment_id);
  assert.equal(second.lines[0].shipped_qty, 2);
  assert.equal((await receive(second.shipment_id, "2")).data.source_status, "RECEIVED");
  const storedSigned = await prisma.shipment.findUniqueOrThrow({ where: { id: second.shipment_id } });
  // Recreate an interrupted legacy status finalization using isolated synthetic rows.
  await prisma.order.update({ where: { id: hf.id }, data: { status: "SHIPPED" } });
  await receiveShipment(second.shipment_id);
  assert.equal((await project()).source_status, "RECEIVED");
  const end = new Date();
  await prisma.order.update({ where: { id: hf.id }, data: { status: "COMPLETED", completedAt: end } });
  const completed = await prisma.order.findUniqueOrThrow({ where: { id: hf.id } });
  await receiveShipment(second.shipment_id);
  await finalizeOrderIfReady(hf.id);
  assert.deepEqual(await prisma.order.findUniqueOrThrow({ where: { id: hf.id } }), completed);
  assert.deepEqual(await prisma.shipment.findUniqueOrThrow({ where: { id: second.shipment_id } }), storedSigned);
  assert.deepEqual(await oldOrder(), before);
  console.log(JSON.stringify({ environment: "isolated SQLite, original supplier routes and fulfillment services",
    original_and_new_order_match: true, milli_per_unit: 4321, unit: soap.unit, quantity: 1.25, total_milli: quote.total_milli,
    concurrent_confirms: 4, new_orders_for_same_key: 1, statuses: ["PENDING", "CONFIRMED", "SHIPPED", "RECEIVED"],
    original_store_actor_reused: true, cross_store_blocked: true, warehouse_scope_enforced: true, price_change_rejected: true,
    receipt_fault_rolled_back_order: true, previous_order_unchanged: true, two_store_full_chain: true,
    partial_split_received: [1, 2], native_and_diy_concurrent_receipt: true, first_signed_at_stable: true,
    interrupted_finalization_repaired: true, completed_order_unchanged: true, production_writes: 0 }));
}
run().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => prisma.$disconnect());
