"use strict";
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function run(origin, width) {
  const browser = await chromium.launch({ executablePath: process.env.CARD_TEST_BROWSER, headless: true });
  try {
    const ctx = await browser.newContext({ viewport: { width, height: 850 } });
    await ctx.route("**/*", (route) => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await ctx.newPage(), errors = [];
    page.on("pageerror", (err) => errors.push(err.message));
    const id = (name) => page.locator("#" + name);
    async function begin() {
      await id("card-no").fill("000010001");
      await id("card-no").press("Enter");
      await id("start-sale").getByText("用本卡赠送金收银").waitFor();
      await id("start-sale").click();
      await page.getByRole("button", { name: "添加初级专业70分钟", exact: true }).click();
      if (width <= 760) await id("mobile-cart").click();
      assert(!(await id("gift-informed").isChecked()));
      assert(await id("send-code").isDisabled());
      await id("gift-informed").check();
    }
    async function confirm() {
      await id("send-code").click();
      await id("sms-code").fill("654321");
      await id("charge").click();
    }
    await page.goto(origin + "/card/");
    await id("username").fill("cashier");
    await id("password").fill("synthetic-credential");
    await id("password").press("Enter");
    await id("card-no").fill("000010003");
    await id("card-no").press("Enter");
    await id("profile-fields").getByText("¥6822.00", {exact:true}).waitFor();
    assert.equal(await id("start-sale").textContent(), "选项目收银");
    await id("switch-card").click();
    await begin();
    assert(await id("gift-other-row").isHidden());
    assert.equal(await id("after").textContent(), "¥100.10");
    await page.route("**/api/debits", (route) => route.abort(), { times: 1 });
    await confirm();
    await id("recover").waitFor();
    await page.reload();
    await id("start-sale").click();
    if (width <= 760) await id("mobile-cart").click();
    assert(await id("gift-informed").isChecked());
    await confirm();
    await id("receipt").getByText("已扣款 ¥199.90", { exact: true }).waitFor();
    assert((await id("receipt").innerText()).includes("店长知悉"));
    await begin();
    assert((await id("gift-other-label").textContent()).includes("¥99.80"));
    assert(await id("send-code").isDisabled());
    await id("gift-other").check();
    assert.equal(await id("charge").textContent(), "确认赠送金抵扣 ¥100.10");
    await confirm();
    await id("receipt").getByText("已扣款 ¥100.10", { exact: true }).waitFor();
    assert((await id("receipt").innerText()).includes("其他实付 ¥99.80"));
    await id("receipt").getByRole("button", { name: "查看扣款记录" }).click();
    await id("history-rows").getByText(/本卡赠送金.*店长知悉.*99.80/).waitFor();
    assert.deepEqual(errors, []);
    console.log("Gift-only and split checkout, manager note and uncertain-order recovery verified at " + width + "px");
  } finally {
    await browser.close();
  }
}
run(process.argv[2], Number(process.argv[3])).catch((err) => { console.error(err); process.exitCode = 1; });
