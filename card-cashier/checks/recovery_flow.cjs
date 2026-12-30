"use strict";
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function run(origin, width) {
  const browser = await chromium.launch({ executablePath: process.env.CARD_TEST_BROWSER, headless: true });
  try {
    async function login(username) {
      const ctx = await browser.newContext({ viewport: { width, height: 850 } });
      await ctx.route("**/*", (route) => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
      const page = await ctx.newPage();
      page.setDefaultTimeout(9000);
      await page.goto(origin + "/card/");
      await page.locator("#username").fill(username);
      await page.locator("#password").fill("synthetic-credential");
      await page.locator("#password").press("Enter");
      await page.locator("#account").waitFor();
      return page;
    }
    const till = await login("cashier"), admin = await login("admin");
    const field = (page, id) => page.locator("#" + id);
    const click = (page, id) => field(page, id).click();
    const content = (page, id, text) => field(page, id).getByText(text).waitFor();
    async function checkout() {
      await click(till, "start-sale");
      if (width <= 760) await click(till, "mobile-cart");
    }
    await field(till, "card-no").fill("000010001");
    await field(till, "card-no").press("Enter");
    await click(till, "start-sale");
    await till.getByRole("button", {name:"添加修脚30分钟",exact:true}).click();
    if (width <= 760) await click(till, "mobile-cart");
    await click(till, "send-code");
    await content(till, "sms-instruction", /接收号码尾号 1234/);
    await click(till, "checkout-sms-help");
    await click(till, "check-delivery");
    await content(till, "delivery-result", /本单项目已保留/);
    await click(till, "report-phone");
    await field(till, "claim-note").fill("顾客到店，原号码已停用");
    await field(till, "claim-present").check();
    await click(till, "tab-history");
    await click(till, "tab-sale");
    assert.equal(await field(till, "claim-note").inputValue(), "顾客到店，原号码已停用");
    assert(await field(till, "claim-present").isChecked());
    await click(till, "claim-submit");
    await content(till, "claim-status", /待管理员核对/);
    await click(admin, "tab-manual");
    const row = admin.locator("[data-claim-id='1']");
    await row.getByRole("button", {name:"查看新店保存的原卡资料"}).click();
    await row.getByText("甲方测试", {exact:true}).waitFor();
    await row.getByLabel("顾客提供的独立凭据").selectOption("records");
    await row.locator("textarea").fill("已核对顾客本人留存的原消费单");
    await row.getByRole("button", {name:"已核实归属，允许换绑"}).click();
    await content(admin, "claims-rows", "没有待处理的认领。");
    assert.equal(await row.count(), 0);
    await click(till, "refresh-member");
    await field(till, "claim-title").getByText(/完成换绑/).waitFor();
    await click(till, "claim-title");
    await field(till, "claim-method").selectOption("pin");
    await field(till, "claim-present").check();
    await field(till, "claim-pin").fill("246810");
    await click(till, "tab-history");
    await click(till, "tab-sale");
    assert.equal(await field(till, "claim-pin").inputValue(), "");
    assert.equal(await field(till, "claim-method").inputValue(), "pin");
    await field(till, "claim-pin").fill("246810");
    await field(till, "claim-pin-again").fill("246810");
    await click(till, "claim-submit");
    await content(till, "claim-status", /已认领/);
    await checkout();
    assert.equal(await field(till, "sum").innerText(), "¥79.90");
    await click(till, "send-code");
    await field(till, "sms-code").fill("246810");
    await click(till, "charge");
    await content(till, "receipt", "已扣款 ¥79.90");
    await click(admin, "tab-history");
    const original = admin.locator('[data-receipt-id="1"]');
    await original.locator(".order-toggle").click();
    await original.getByText("指派接手", {exact:true}).click();
    await original.getByLabel("接手收银员").selectOption({label:"relief"});
    await original.getByLabel("指派原因").fill("原经手收银员已下班");
    await original.getByRole("button", {name:"确认指派"}).click();
    await original.getByText(/接手人 relief/).waitFor();
    const relief = await login("relief");
    await click(relief, "tab-history");
    await click(relief, "history-requests");
    await relief.getByRole("button", {name:/办理原单 1/}).click();
    await relief.locator('[data-receipt-id="1"] .order-toggle').click();
    await relief.locator('[data-receipt-id="1"]').getByRole("button", {name:"申请更正"}).click();
    await content(relief, "correction-title", "更正收银单 1");
    for (const page of [till, admin, relief])
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    console.log(width + "px PASS: number recovery, delivery status, draft, approval queue, PIN sale and assigned correction.");
  } finally {
    await browser.close();
  }
}
run(process.argv[2], Number(process.argv[3])).catch((error) => {
  console.error(error);
  process.exitCode = 1;
});
