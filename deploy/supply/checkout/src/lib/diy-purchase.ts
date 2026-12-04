import { createHash } from "node:crypto";
import type { Prisma } from "@prisma/client";
import { z } from "zod";
import { MAX_ORDER_QTY } from "@/lib/constants";
import { prisma } from "@/lib/db";
import { roundQty } from "@/lib/format";
import { receiveShipment } from "@/lib/fulfillment";
import { notifyNewOrder } from "@/lib/notify";
import { prepareOrder } from "@/lib/orders";

export const storeNames = { "KH-001": "紫薇壹号店", "KH-002": "华富世家店" } as const;
export type SourceCode = keyof typeof storeNames;
export type Principal = { storeCode: SourceCode; userId: string };

const item = z.object({
  code: z.string().trim().min(1).max(120),
  qty: z.number().positive().max(MAX_ORDER_QTY).refine(qty => roundQty(qty) === qty),
}).strict();
const items = z.array(item).min(1).max(100).refine(rows => new Set(rows.map(row => row.code)).size === rows.length);
const orderNo = z.string().regex(/^HXY[0-9]{8}-[0-9]{4}$/);
const counted = z.array(z.object({ code: z.string().min(1).max(120), unit: z.string().min(1).max(50),
  quantity: z.string().regex(/^\d{1,6}(?:\.\d{1,2})?$/) }).strict()).min(1).max(500);
const base = z.object({ store_code: z.enum(["KH-001", "KH-002"]), request_id: z.uuid() }).strict();
export const purchaseMessage = z.discriminatedUnion("action", [
  base.extend({ action: z.literal("preview"), items }),
  base.extend({ action: z.literal("confirm"), items, quote_id: z.string().regex(/^[a-f0-9]{64}$/) }),
  base.extend({ action: z.literal("lookup") }),
  base.extend({ action: z.literal("order_lookup"), order_no: orderNo }),
  base.extend({ action: z.literal("receive"), order_no: orderNo, shipment_id: z.string().min(1).max(100), lines: counted }),
]);

type Message = z.infer<typeof purchaseMessage>;
type Cart = z.infer<typeof items>;
type Receipt = { state: "ordered"; quote_id: string; order_no: string; total_milli: number; source_status: string; source_updated_at: string } |
               { state: "rejected"; quote_id: string; message: string };
type ReceiptRow = { intentHash: string; receipt: string | null };

export class PurchaseError extends Error {
  constructor(public readonly status: number, message: string) { super(message); }
}

function digest(value: unknown) {
  return createHash("sha256").update(JSON.stringify(value)).digest("hex");
}

async function activeStore(tx: Prisma.TransactionClient, actor: Principal) {
  const store = await tx.store.findUnique({ where: { code: actor.storeCode }, select: { id: true, name: true, status: true } });
  if (!store || store.name !== storeNames[actor.storeCode] || store.status !== "ACTIVE") {
    throw new PurchaseError(403, "供货门店未开通采购");
  }
  const assigned = await tx.user.findFirst({
    where: { id: actor.userId, role: "STORE", status: "ACTIVE", storeId: store.id }, select: { name: true },
  });
  if (!assigned) throw new PurchaseError(403, "供货采购身份未开通");
  return { ...store, actorName: assigned.name };
}

async function scopedQuote(tx: Prisma.TransactionClient, actor: Principal, rows: Cart) {
  const store = await activeStore(tx, actor);
  const available = await tx.product.findMany({
    where: { code: { in: rows.map(row => row.code) }, status: "ACTIVE", warehouse: { code: "001", name: "荷小悦仓" } },
    select: { code: true, id: true },
  });
  const byCode = new Map(available.map(p => [p.code, p.id]));
  if (byCode.size !== rows.length) throw new PurchaseError(422, "部分商品已停用或不在荷小悦仓，请调整采购车");
  const input = { storeId: store.id, userId: actor.userId, orderer: store.actorName, items: rows.map(row => ({ productId: byCode.get(row.code)!, qty: row.qty })) };
  let prepared;
  try {
    prepared = await prepareOrder(input, tx);
  } catch (error) {
    if (error instanceof Error && /^(库存不足|库存校验失败)/.test(error.message)) {
      throw new PurchaseError(422, error.message.startsWith("库存不足") ? error.message.slice(0, 500) : "供货仓暂时无法核验库存");
    }
    throw error;
  }
  const lines = prepared.detail.map(({ product, qty, price, amount }) => ({
    code: product.code, name: product.name, unit: product.unit, qty, unit_price_milli: price, amount_milli: amount,
  }));
  const warnings = prepared.stockError ? ["供货仓暂时无法核验库存，下单后需供货方确认"] :
    prepared.warnings.map(w => w.name + "供货仓库存不足，下单后需供货方确认");
  const details = { lines, total_milli: prepared.totalAmount, warnings };
  return { prepared, quote: { ...details, id: digest([actor.storeCode, details]) } };
}

async function receiptFor(tx: Prisma.TransactionClient, store: SourceCode, request: string) {
  const rows = await tx.$queryRaw<ReceiptRow[]>`SELECT "intentHash", "receipt" FROM "DiyPurchaseReceipt"
    WHERE "storeCode" = ${store} AND "requestId" = ${request}`;
  return rows[0];
}

async function shipmentSnapshot(tx: Prisma.TransactionClient, storeId: string, number: string) {
  const warehouse = await tx.warehouse.findFirst({ where: { code: "001", name: "荷小悦仓" }, select: { id: true } });
  if (!warehouse) throw new PurchaseError(403, "供货仓无法核对");
  const order = await tx.order.findFirst({ where: { orderNo: number, storeId, OR: [
    { items: { some: { OR: [{ warehouseId: warehouse.id }, { warehouseId: null, product: { warehouseId: warehouse.id } }] } } },
    { pickLists: { some: { warehouseId: warehouse.id } } },
  ] }, select: { id: true, status: true, updatedAt: true, shipments: {
    where: { status: { in: ["SHIPPED", "RECEIVED"] } }, orderBy: [{ createdAt: "asc" }, { id: "asc" }],
    select: { id: true, shipmentNo: true, status: true, shippedAt: true, receivedAt: true, pickLists: {
      where: { status: "SHIPPED" }, select: { warehouseId: true, items: { where: { pickedQty: { gt: 0 } },
        orderBy: { id: "asc" }, select: { id: true, orderItemId: true, code: true, name: true, unit: true, pickedQty: true } } } },
    } },
  } });
  if (!order) throw new PurchaseError(404, "本店没有这张荷小悦供货单");
  return { order_id: order.id, order_no: number, source_status: order.status, source_updated_at: order.updatedAt.toISOString(),
    shipments: order.shipments.flatMap(batch => {
      const lines = batch.pickLists.filter(pick => pick.warehouseId === warehouse.id).flatMap(pick => pick.items.map(i => ({
        line_id: i.id, order_item_id: i.orderItemId, code: i.code, name: i.name, unit: i.unit, shipped_qty: i.pickedQty,
      })));
      return lines.length ? [{ shipment_id: batch.id, shipment_no: batch.shipmentNo, status: batch.status,
        shipped_at: batch.shippedAt?.toISOString() ?? null, received_at: batch.receivedAt?.toISOString() ?? null,
        all_lines_visible: batch.pickLists.every(p => p.warehouseId === warehouse.id), lines }] : [];
    }) };
}

export async function handlePurchase(actor: Principal, message: Message) {
  if (actor.storeCode !== message.store_code) throw new PurchaseError(403, "无权操作其他门店采购");
  const reference = { store_code: actor.storeCode, request_id: message.request_id };
  if (message.action === "order_lookup" || message.action === "receive") {
    const snapshot = await prisma.$transaction(async tx => {
      const store = await activeStore(tx, actor);
      const order = await shipmentSnapshot(tx, store.id, message.order_no);
      if (message.action === "order_lookup") return order;
      const batch = order.shipments.find(row => row.shipment_id === message.shipment_id);
      if (!batch || !batch.all_lines_visible) throw new PurchaseError(409, "批次无法在本店确认，请核对原单");
      const counted = new Map<string, number>();
      for (const row of message.lines) {
        const k = JSON.stringify([row.code, row.unit]);
        if (counted.has(k)) throw new PurchaseError(409, "实际收货商品重复");
        counted.set(k, Math.round(Number(row.quantity) * 100));
      }
      const expected = new Map<string, number>();
      for (const row of batch.lines) {
        const k = JSON.stringify([row.code, row.unit]);
        expected.set(k, (expected.get(k) || 0) + Math.round(row.shipped_qty * 100));
      }
      if (counted.size !== expected.size || [...expected].some(([k, qty]) => counted.get(k) !== qty)) {
        throw new PurchaseError(409, "实点数量与本批实发数量不符，请核对差异");
      }
      const signed = batch.status === "RECEIVED" && Boolean(batch.received_at);
      if (!signed && batch.status !== "SHIPPED") throw new PurchaseError(409, "本批次当前不能签收");
      // Historical orders can be read, but source-side writes require a confirmed DIY receipt.
      const claims = await tx.$queryRaw<{ present: number }[]>`SELECT 1 as present FROM "DiyPurchaseReceipt"
        WHERE "storeCode"=${actor.storeCode} AND json_extract("receipt",'$.state')='ordered'
          AND json_extract("receipt",'$.order_no')=${message.order_no} LIMIT 1`;
      if (!claims.length) {
        if (signed) return order;
        throw new PurchaseError(403, "请由原商城签收这张供货单");
      }
      await receiveShipment(batch.shipment_id, tx);
      if (signed) return shipmentSnapshot(tx, store.id, message.order_no);
      const user = await tx.user.findUniqueOrThrow({ where: { id: actor.userId }, select: { name: true } });
      await tx.auditLog.create({ data: { actorId: actor.userId, actorName: user.name, actorRole: "STORE",
        action: "SHIPMENT_RECEIVE", targetType: "ORDER", targetId: order.order_id, targetLabel: order.order_no,
        detail: JSON.stringify({ shipmentId: batch.shipment_id }) } });
      return shipmentSnapshot(tx, store.id, message.order_no);
    }, { maxWait: 10000, timeout: 20000 });
    return { ...reference, state: "shipment_snapshot", ...snapshot };
  }
  if (message.action === "lookup") {
    return prisma.$transaction(async tx => {
      const store = await activeStore(tx, actor);
      const row = await receiptFor(tx, actor.storeCode, message.request_id);
      if (!row?.receipt) return { ...reference, state: "absent" };
      const receipt: Receipt = JSON.parse(row.receipt);
      if (receipt.state === "rejected") return { ...reference, ...receipt };
      return { ...reference, ...receipt, ...await shipmentSnapshot(tx, store.id, receipt.order_no) };
    });
  }

  const rows = [...message.items].sort((a, b) => a.code < b.code ? -1 : a.code > b.code ? 1 : 0);
  if (message.action === "preview") {
    const { quote } = await prisma.$transaction(tx => scopedQuote(tx, actor, rows), { timeout: 15000 });
    return { ...reference, state: "quoted", quote };
  }

  const intent = digest([actor.storeCode, rows, message.quote_id]);
  const result = await prisma.$transaction(async tx => {
    // Claim before reading business rows so concurrent SQLite writers serialize on the same key.
    await tx.$executeRaw`INSERT INTO "DiyPurchaseReceipt" ("storeCode","requestId","intentHash")
      VALUES (${actor.storeCode},${message.request_id},${intent})
      ON CONFLICT ("storeCode","requestId") DO NOTHING`;
    const row = await receiptFor(tx, actor.storeCode, message.request_id);
    if (!row || row.intentHash !== intent) throw new PurchaseError(409, "同一采购请求号的内容不同");
    if (row.receipt) return { receipt: JSON.parse(row.receipt) as Receipt, newOrderId: null };

    let current: Awaited<ReturnType<typeof scopedQuote>> | undefined;
    let rejection: string | undefined;
    try {
      current = await scopedQuote(tx, actor, rows);
      if (current.quote.id !== message.quote_id) rejection = "单价、单位或供货情况有变化，请重新预览后确认";
    } catch (error) {
      if (!(error instanceof PurchaseError)) throw error;
      rejection = error.message;
    }
    let receipt: Receipt;
    let newOrderId: string | null = null;
    if (rejection || !current) {
      receipt = { state: "rejected", quote_id: message.quote_id, message: rejection || "请重新预览采购车" };
    } else {
      const order = await current.prepared.save(tx);
      newOrderId = order.id;
      receipt = { state: "ordered", quote_id: message.quote_id, order_no: order.orderNo, total_milli: order.totalAmount,
        source_status: order.status, source_updated_at: order.updatedAt.toISOString() };
    }
    await tx.$executeRaw`UPDATE "DiyPurchaseReceipt" SET "receipt" = ${JSON.stringify(receipt)}
      WHERE "storeCode" = ${actor.storeCode} AND "requestId" = ${message.request_id}`;
    return { receipt, newOrderId };
  }, { maxWait: 10000, timeout: 20000 });
  if (result.newOrderId) await notifyNewOrder(result.newOrderId);
  return { ...reference, ...result.receipt };
}
