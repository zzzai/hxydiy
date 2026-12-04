"use strict";
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function run(origin, width) {
  const browser = await chromium.launch({
    executablePath: process.env.CARD_TEST_BROWSER,
    headless: true,
  });
  try {
    async function login(role) {
      const ctx = await browser.newContext({ viewport: { width, height: 850 } });
      await ctx.route("**/*", (r) =>
        new URL(r.request().url()).origin === origin ? r.continue() : r.abort(),
      );
      await ctx.addInitScript(() => {
        window.print = () => {
          document.body.dataset.printRequested = "true";
        };
      });
      const page = await ctx.newPage();
      page.setDefaultTimeout(7500);
      await page.goto(origin + "/card/");
      await page.locator("#username").fill(role);
      await page.locator("#password").fill("synthetic-credential");
      await page.locator("#password").press("Enter");
      await page.locator("#account").waitFor();
      return page;
    }
    async function printed(page, link, text) {
      const opened = page.waitForEvent("popup");
      await link.click();
      const view = await opened;
      await view.locator('body[data-print-requested="true"]').waitFor();
      assert((await view.locator("main").innerText()).includes(text));
      await view.emulateMedia({ media: "print" });
      assert.equal(await view.locator("#print").isVisible(), false);
      const pdf = await view.pdf({ preferCSSPageSize: true });
      assert(pdf.length > 1000 && pdf.subarray(0, 4).toString() === "%PDF");
      await view.close();
    }
    const till = await login("cashier"),
      admin = await login("admin");
    await till.locator("#card-no").fill("000010002");
    await till.locator("#card-no").press("Enter");
    await till.locator("#start-sale").click();
    await till.getByRole("button", { name: "添加初级专业70分钟", exact: true }).click();
    await till.getByRole("button", { name: "添加修脚30分钟", exact: true }).click();
    if (width <= 760) await till.locator("#mobile-cart").click();
    await till.getByRole("button", { name: "增加初级专业70分钟加钟次数" }).click();
    await till.locator("#manual-evidence summary").click();
    await till.locator("#evidence-type").selectOption("topup");
    await till.locator("#evidence-ref").fill("Synthetic receipt 73");
    await till.locator("#evidence-shown").check();
    await till.locator("#submit-manual").click();
    await till.locator("#manual-rows").getByText("申请 1 · 待核验 · 尚未扣款").waitFor();
    assert.equal(await till.locator("#manual-rows").getByRole("link").count(), 0);
    await admin.locator("#tab-manual").click();
    const row = admin.locator("[data-manual-id='1']");
    await row.getByRole("button", { name: "查看原店档案" }).click();
    await row.getByText("乙方测试", { exact: true }).waitFor();
    await row.locator("textarea").fill("Matched synthetic original charge slip");
    await row.getByRole("checkbox").check();
    await row.getByRole("button", { name: "批准并扣款 ¥379.70" }).click();
    await row.getByText("申请 1 · 已批准并扣款").waitFor();
    await printed(admin, row.getByRole("link", { name: "打印小票" }), "¥220.30");
    await till.locator("#manual-refresh").click();
    await till.locator("#manual-rows").getByText("已入账 · 收银单 1").waitFor();
    assert(await till.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await till.locator("#tab-history").click();
    await till.locator("#history-query").fill("0002");
    await till.locator("#history-query").press("Enter");
    await till.locator('#history-export[href$="q=0002"]').waitFor();
    await printed(till, till.locator("#history-print"), "共 1 笔 · 实扣合计 ¥379.70");
    const started = till.waitForEvent("download");
    await till.locator("#history-export").click();
    const download = await started,
      chunks = [];
    for await (const chunk of await download.createReadStream()) chunks.push(chunk);
    const csv = Buffer.concat(chunks).toString("utf8");
    assert(csv.includes("人工核验") && csv.includes("379.70") && csv.includes("220.30"));
    assert(!csv.includes("Synthetic receipt 73"));
    console.log(
      width +
        "px PASS: manual request, independent approval, receipt PDF, filtered report PDF and CSV.",
    );
  } finally {
    await browser.close();
  }
}
run(process.argv[2], Number(process.argv[3])).catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
