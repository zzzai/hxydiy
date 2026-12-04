"use strict";
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function run(origin, width) {
  const browser = await chromium.launch({ executablePath: process.env.CARD_TEST_BROWSER, headless: true });
  try {
    const ctx = await browser.newContext({ viewport: { width, height: 820 } });
    await ctx.route("**/*", (route) => new URL(route.request().url()).origin === origin ? route.continue() : route.abort());
    const page = await ctx.newPage(), errors = [];
    page.on("pageerror", (err) => errors.push(err.message));
    page.setDefaultTimeout(8000);
    const id = (name) => page.locator("#" + name);
    const click = (name) => id(name).click();
    const button = (box, name) => box.getByRole("button", { name, exact: true });
    const amount = id("custom-amount"), description = id("custom-description");
    const back = button(page, "返回查会员");
    const row = (box, name) => id(box).getByRole("group", { name, exact: true });
    async function pickMember() {
      await id("card-no").fill("000010001");
      await id("card-no").press("Enter");
      await back.waitFor();
    }
    async function save(value) {
      await amount.fill(value);
      await amount.press("Enter");
    }
    async function checkout() {
      if (width <= 760) await click("mobile-cart");
    }
    await page.goto(origin + "/card/");
    await id("username").fill("cashier");
    await id("password").fill("synthetic-credential");
    await id("password").press("Enter");
    await pickMember();
    await back.click();
    assert(await id("card-no").evaluate((node) => node === document.activeElement));
    await pickMember();
    await click("start-sale");
    await click("custom-project");
    assert(await description.evaluate((node) => node === document.activeElement));
    await save("12.34");
    await id("custom-error").getByText(/项目或产品/).waitFor();
    await description.fill("艾草足浴包");
    await description.press("Enter");
    assert(await amount.evaluate((node) => node === document.activeElement));
    for (const invalid of ["", "0", "-1", "1.234", "2e2"]) {
      await save(invalid);
      await id("custom-error").waitFor();
      assert(await amount.isVisible());
    }
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    await id("custom-cancel").click();
    assert(await id("totals").isHidden());
    await click("custom-project");
    await description.fill("试用装");
    await save(".01");
    await checkout();
    assert.equal(await id("sum").textContent(), "¥0.01");
    page.once("dialog", (dialog) => dialog.dismiss());
    await back.click();
    assert.equal(await id("sum").textContent(), "¥0.01");
    assert((await id("basket").innerText()).includes("试用装"));
    page.once("dialog", (dialog) => dialog.accept());
    await back.click();
    assert(await id("card-no").evaluate((node) => node === document.activeElement));
    await pickMember();
    await click("start-sale");
    await click("custom-project");
    assert.equal(await description.inputValue(), "");
    await description.fill("艾草足浴包");
    await save("600.01");
    await checkout();
    await id("shortfall").waitFor();
    assert(await id("payment").isHidden());
    await button(id("basket"), "编辑自定义项目").click();
    await save("12.34");
    if (width <= 760) await click("back-menu");
    await button(page, "添加修脚30分钟").click();
    await click("custom-project");
    assert.equal(await amount.inputValue(), "");
    await description.fill("肩颈护理");
    await amount.fill("25.50");
    await click("custom-add-next");
    assert(await description.evaluate((node) => node === document.activeElement));
    assert.equal(await description.inputValue(), "");
    assert.equal(await amount.inputValue(), "");
    await id("custom-added").getByText(/肩颈护理/).waitFor();
    await description.fill("肩颈护理");
    await save("25.51");
    await checkout();
    assert.equal(await id("sum").textContent(), "¥143.25");
    await button(row("basket", "肩颈护理 ¥25.51"), "移除项目").click();
    assert.equal(await row("basket", "肩颈护理 ¥25.50").count(), 1);
    await click("send-code");
    await id("sms-code").fill("654321");
    await button(row("basket", "艾草足浴包 ¥12.34"), "编辑自定义项目").click();
    assert(await id("custom-add-next").isHidden());
    assert.equal(await amount.inputValue(), "12.34");
    assert.equal(await description.inputValue(), "艾草足浴包");
    await description.fill("艾草足浴包 1 盒");
    await save("12.34");
    assert(await id("confirmation").isHidden());
    assert.equal(await id("sms-code").inputValue(), "");
    assert.equal(await id("sum").textContent(), "¥117.74");
    await click("send-code");
    await id("sms-code").fill("654321");
    await page.route("**/api/debits", (route) => route.abort(), { times: 1 });
    await click("charge");
    await id("recover").waitFor();
    await back.click();
    await id("notice").getByText(/先核对上一笔/).waitFor();
    await page.reload();
    await click("start-sale");
    await checkout();
    assert.equal(await id("sum").textContent(), "¥117.74");
    await row("basket", "肩颈护理 ¥25.50").waitFor();
    await click("send-code");
    await id("sms-code").fill("654321");
    assert((await id("basket").innerText()).includes("艾草足浴包 1 盒"));
    await click("charge");
    await id("receipt").getByText("已扣款 ¥117.74", {exact:true}).waitFor();
    await id("receipt").locator("summary").click();
    assert((await id("receipt").innerText()).includes("艾草足浴包 1 盒 · 手输金额 ¥12.34"));
    assert((await id("receipt").innerText()).includes("肩颈护理 · 手输金额 ¥25.50"));
    await button(id("receipt"), "查看扣款记录").click();
    await button(id("history-rows"), "申请更正").click();
    await button(row("change-menu", "艾草足浴包 1 盒 ¥12.34"), "编辑自定义项目").click();
    assert.equal(await description.inputValue(), "艾草足浴包 1 盒");
    assert.equal(await amount.inputValue(), "12.34");
    await description.fill("艾草足浴包礼盒");
    await save("12.34");
    await id("change-reason").fill("核对品名");
    assert(await id("send-change").isEnabled());
    assert((await id("change-totals").innerText()).includes("金额不变"));
    await button(row("change-menu", "艾草足浴包礼盒 ¥12.34"), "编辑自定义项目").click();
    await save("13.34");
    assert((await id("change-totals").innerText()).includes("需补扣 ¥1.00"));
    await button(row("change-menu", "艾草足浴包礼盒 ¥13.34"), "移除项目").click();
    await row("change-menu", "肩颈护理 ¥25.50").waitFor();
    await id("change-add-sku").selectOption("custom-price");
    await click("change-add");
    await description.fill("艾草足浴包礼盒");
    await save("12.84");
    await id("change-reason").fill("现场核对手输金额");
    await click("send-change");
    await id("request-rows").getByText(/待处理/).first().waitFor();
    assert((await id("request-rows").innerText()).includes("¥0.50"));
    assert.deepEqual(errors, []);
    console.log("Multiple custom prices, checkout recovery and line-specific correction verified at " + width + "px");
  } finally {
    await browser.close();
  }
}
run(process.argv[2], Number(process.argv[3])).catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
