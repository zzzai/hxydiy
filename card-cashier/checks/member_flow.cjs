"use strict";
const assert = require("node:assert/strict");
const { chromium } = require("playwright");

async function run(origin, width) {
  const browser = await chromium.launch({
    executablePath: process.env.CARD_TEST_BROWSER,
    headless: true,
  });
  try {
    const page = await browser.newPage({ viewport: { width, height: 850 } });
    page.setDefaultTimeout(7000);
    const errors = [],
      writes = [];
    page.on("pageerror", (err) => errors.push(err.message));
    page.on("request", (r) => {
      if (/\/api\/(quote|debit-code|debits)$/.test(r.url())) writes.push(r.url().split("/").pop());
    });
    await page.route("**/*", (route) =>
      new URL(route.request().url()).origin === origin ? route.continue() : route.abort(),
    );
    const id = (value) => page.locator("#" + value);
    const profile = id("member-profile");
    const pair = (label) =>
      profile
        .locator("dt")
        .filter({ hasText: new RegExp("^" + label + "$") })
        .locator("..")
        .locator("dd");
    const login = async (role) => {
      await id("username").fill(role);
      await id("password").fill("synthetic-credential");
      await id("password").press("Enter");
      await id("account").waitFor();
    };
    const check = async (name) => {
      await profile.waitFor();
      assert.equal(await pair("会员姓名").innerText(), name);
      assert.equal(await profile.locator(".profile-group:not(:first-child) dt").count(), 22);
      assert.equal(await id("sale-layout").isVisible(), false);
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    };
    const exactCard = async () => {
      await id("card-no").fill("000010001");
      await id("card-no").press("Enter");
      await check("甲方测试");
    };
    await page.goto(origin + "/card/");
    await login("cashier");
    await id("card-no").fill("1234");
    const matches = id("matches").getByRole("button");
    await matches.nth(1).waitFor();
    assert.equal(await matches.count(), 2);
    assert(!(await id("matches").innerText()).includes("甲方测试"));
    // Deliver the first selection last to catch an out-of-order response replacing the member.
    let releaseFirst, markStarted, markHandled;
    const gate = new Promise((r) => {
      releaseFirst = r;
    });
    const firstStarted = new Promise((r) => {
      markStarted = r;
    });
    const firstHandled = new Promise((r) => {
      markHandled = r;
    });
    let first = true;
    await page.route("**/api/member", async (route) => {
      if (!first) return route.continue();
      first = false;
      const response = await route.fetch();
      markStarted();
      await gate;
      await route.fulfill({ response });
      markHandled();
    });
    await matches.nth(0).click();
    await firstStarted;
    await matches.nth(1).click();
    await check("乙方测试");
    releaseFirst();
    await firstHandled;
    await page.waitForLoadState("networkidle");
    await check("乙方测试");
    assert.equal(await pair("手机号").innerText(), "139****1234");
    assert.equal(await id("start-sale").isVisible(), false);
    await id("switch-card").click();
    assert.equal(await id("profile-fields").textContent(), "");
    await exactCard();
    assert((await id("member").innerText()).includes("原卡号 000010001"));
    assert((await id("member").innerText()).includes("原留手机号 13900001234"));
    assert.equal(await pair("性别").innerText(), "原表未填");
    assert.equal(await pair("卡号").innerText(), "000010001");
    assert.equal(await pair("赠送金余额").innerText(), "70.00");
    assert.equal(await pair("转入本金").innerText(), "¥600.00");
    assert.equal(await pair("总充值金额").innerText(), "800.00");
    assert.deepEqual(writes, []);
    await id("start-sale").click();
    assert(!(await id("member").innerText()).includes("13900001234"));
    await page.getByRole("button", { name: "添加初级专业70分钟" }).click();
    await id("view-profile").click();
    await check("甲方测试");
    assert.deepEqual(writes, []);
    await id("start-sale").click();
    if (width <= 760) await id("mobile-cart").click();
    assert.equal(await id("sum").innerText(), "¥199.90");
    await id("send-code").click();
    await id("sms-code").fill("654321");
    await id("charge").click();
    await id("receipt").getByText("已扣款 ¥199.90").waitFor();
    await exactCard();
    assert.equal(await pair("本店已扣").innerText(), "¥199.90");
    assert.equal(await pair("扣款笔数").innerText(), "1");
    assert((await id("member").innerText()).includes("¥400.10"));
    assert.equal(await pair("卡内余额").innerText(), "600.00");
    assert((await id("member-receipts").innerText()).includes("初级专业 70分钟"));
    await id("logout").click();
    await id("login-screen").waitFor();
    assert.equal(await id("profile-fields").textContent(), "");
    await login("admin");
    await id("tab-sale").click();
    await exactCard();
    assert.equal(await id("start-sale").isVisible(), false);
    assert((await id("member-receipts").innerText()).includes("¥199.90"));
    assert.deepEqual(writes, ["quote", "debit-code", "debits"]);
    assert.deepEqual(errors, []);
    console.log("Member profile, role, checkout and selection race verified at " + width + "px");
  } finally {
    await browser.close();
  }
}
run(process.argv[2], Number(process.argv[3])).catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
