import { readFile } from "node:fs/promises";
import { handlePurchase, purchaseMessage, PurchaseError, storeNames, type SourceCode } from "@/lib/diy-purchase";
import { prisma } from "@/lib/db";

async function run() {
  const code = process.argv[2] as SourceCode;
  if (!Object.hasOwn(storeNames, code)) throw new PurchaseError(403, "采购身份无效");
  const config = JSON.parse(await readFile(process.env.HXY_DIY_PURCHASE_ACTOR_FILE || "/etc/hxy-diy-purchase/store-actors.json", "utf8"));
  const userId = config[code]?.user_id;
  if (typeof userId !== "string" || !userId) throw new PurchaseError(403, "供货采购身份未开通");
  const chunks: Buffer[] = [];
  let size = 0;
  for await (const input of process.stdin) {
    const data = Buffer.from(input);
    size += data.length;
    if (size > 65536) throw new PurchaseError(413, "采购请求过长");
    chunks.push(data);
  }
  const checked = purchaseMessage.safeParse(JSON.parse(Buffer.concat(chunks).toString("utf8")));
  if (!checked.success) throw new PurchaseError(422, "采购商品、数量或请求信息无效");
  const result = await handlePurchase({ storeCode: code, userId }, checked.data);
  process.stdout.write(JSON.stringify({ status: 200, data: result }));
}
run().catch(error => {
  const expected = error instanceof PurchaseError;
  process.stdout.write(JSON.stringify({ status: expected ? error.status : 503,
    data: { error: expected ? error.message : "供货回执暂不可用" } }));
}).finally(() => prisma.$disconnect());
