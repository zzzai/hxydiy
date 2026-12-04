import { createHash, timingSafeEqual } from "node:crypto";
import { readFile } from "node:fs/promises";
import { NextResponse } from "next/server";
import { handlePurchase, purchaseMessage, PurchaseError, storeNames, type SourceCode } from "@/lib/diy-purchase";

export const dynamic = "force-dynamic";
export const runtime = "nodejs";

async function principal(request: Request) {
  const code = request.headers.get("x-hxy-store") as SourceCode;
  const bearer = request.headers.get("authorization") || "";
  if (!Object.hasOwn(storeNames, code) || !/^Bearer [A-Za-z0-9_-]{43,128}$/.test(bearer)) {
    throw new PurchaseError(403, "采购身份无效");
  }
  const config = JSON.parse(await readFile(process.env.HXY_DIY_PURCHASE_CREDENTIALS ||
    "/run/secrets/hxy-diy-purchase.json", "utf8"));
  const entry = config[code];
  const other = config[code === "KH-001" ? "KH-002" : "KH-001"];
  const hash = createHash("sha256").update(bearer.slice(7)).digest();
  if (!entry || !entry.user_id || !/^[a-f0-9]{64}$/.test(entry.sha256) ||
      entry.sha256 === other?.sha256 || !timingSafeEqual(hash, Buffer.from(entry.sha256, "hex"))) {
    throw new PurchaseError(403, "采购身份无效");
  }
  return { storeCode: code, userId: String(entry.user_id) };
}

export async function POST(request: Request) {
  const send = (value: unknown, status = 200) =>
    NextResponse.json(value, { status, headers: { "Cache-Control": "private, no-store" } });
  try {
    const actor = await principal(request);
    const text = await request.text();
    if (Buffer.byteLength(text) > 32768) throw new PurchaseError(413, "采购清单过长");
    let raw: unknown;
    try { raw = JSON.parse(text); } catch { throw new PurchaseError(422, "采购格式无效"); }
    const result = purchaseMessage.safeParse(raw);
    if (!result.success) throw new PurchaseError(422, "采购商品、数量或请求信息无效");
    return send(await handlePurchase(actor, result.data));
  } catch (error) {
    if (error instanceof PurchaseError) return send({ error: error.message }, error.status);
    return send({ error: "供货回执暂不可用" }, 503);
  }
}
