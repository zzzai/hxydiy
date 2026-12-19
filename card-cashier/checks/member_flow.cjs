"use strict";
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const path = require("node:path");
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
    const logRows = id("sms-log-rows");
    const openLog = async () => {
      await id("tab-sms-log").click();
      await id("sms-log-count").getByText(/共 [0-9]+ 条/).waitFor();
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth+1));
      assert.equal(await id("tab-sms-log").getAttribute("aria-current"), "page");
    };
    await openLog();
    await id("sms-log-status").getByText("暂无短信发送记录。").waitFor();
    await id("tab-sale").click();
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
    await id("sms-history-open").click();
    await id("sms-history-status").getByText(/暂无你为这张卡/).waitFor();
    await id("sms-history-close").click();
    assert.equal(await pair("登记手机号").innerText(), "139****1234");
    await page.getByRole("button", { name: "选项目收银", exact: true }).click();
    await page.getByRole("button", { name: "添加明星足疗70分钟", exact: true }).click();
    await page.getByRole("button", { name: "添加SPA70分钟", exact: true }).click();
    if (width <= 760) await id("mobile-cart").click();
    await page.getByRole("button", { name: "增加明星足疗70分钟加钟次数" }).click();
    await page.getByRole("button", { name: "增加SPA70分钟加钟次数" }).click();
    assert.equal(await id("sum").innerText(), "¥1019.60");
    await page.getByRole("button", { name: "减少明星足疗70分钟份数" }).click();
    assert.equal(await id("sum").innerText(), "¥579.80");
    await page.getByRole("button", { name: "减少SPA70分钟份数" }).click();
    await page.getByRole("button", { name: "添加初级专业70分钟", exact: true }).click();
    await page.getByRole("button", { name: "添加修脚30分钟", exact: true }).click();
    if (width <= 760) await id("mobile-cart").click();
    await page.getByRole("button", { name: "增加初级专业70分钟加钟次数" }).click();
    assert.equal(await id("sum").innerText(), "¥379.70");
    assert.equal(await id("after").innerText(), "¥220.30");
    assert((await id("phone-required").innerText()).includes("尚未扣款"));
    assert.equal(await id("send-code").isVisible(), false);
    assert.equal(await id("charge").isEnabled(), false);
    await id("recheck-phone").click();
    await id("checkout-status").getByText("本卡待认领，本单项目已保留。").waitFor();
    assert.equal(await id("sum").innerText(), "¥379.70");
    assert.deepEqual(writes, []);

    // Supplement the original phone only in the disposable test ledger.
    const contacts = [{ number: "000010002", phone: "13911111234" }];
    const sha256 = createHash("sha256").update(JSON.stringify(contacts)).digest("hex");
    execFileSync(
      process.argv[5],
      [
        path.join(__dirname, "..", "manage.py"),
        "--state",
        process.argv[4],
        "bind-phones",
        "--sha256",
        sha256,
        "--count",
        "1",
      ],
      { input: JSON.stringify({ sha256, contacts }) },
    );
    await id("recheck-phone").click();
    await id("send-code").waitFor();
    assert.equal(await id("phone-required").isVisible(), false);
    assert.equal(await id("sum").innerText(), "¥379.70");
    assert.equal(await id("after").innerText(), "¥220.30");
    assert.equal(await id("basket").locator(".cart-row").count(), 2);
    assert.deepEqual(writes, []);
    await id("send-code").click();
    await id("sms-code").fill("654321");
    await id("charge").click();
    await id("receipt").getByText("已扣款 ¥379.70").waitFor();
    await id("tab-history").click();
    const firstSms = page.locator('[data-receipt-id="1"] .debit-sms');
    await firstSms.getByText("短信发送记录").waitFor();
    const checkOverview = async () => {
      assert.equal(await id("history-overview").locator("#consumption:visible").count(), 1);
      assert.equal(await id("history-overview").locator(".overview-card:visible").count(), 5);
      for (const source of ["principal", "gift"])
        assert.match(await id("history-" + source + "-remaining").innerText(), /^¥[\d,.]+$/);
      assert(!(await id("consumption-scope").innerText()).includes("张会员卡"));
    };
    await checkOverview();
    assert((await firstSms.innerText()).includes("手机尾号 1234"));
    assert((await firstSms.innerText()).includes("已受理 · 待回执"));
    assert(!(await firstSms.innerText()).includes("13911111234"));
    assert(!(await firstSms.innerText()).includes("654321"));
    await id("tab-sale").click();
    const saleRequests = ["quote", "debit-code", "debits"];
    assert.deepEqual(writes, saleRequests);
    assert.equal(await id("profile-fields").textContent(), "");
    await exactCard();
    assert((await id("member").innerText()).includes("原卡号 000010001"));
    assert.equal(await pair("登记手机号").innerText(), "139****1234");
    assert.equal(await pair("性别").innerText(), "原表未填");
    assert.equal(await pair("卡号").innerText(), "000010001");
    assert.equal(await pair("赠送金余额").innerText(), "70.00");
    assert.equal(await pair("主卡余额").innerText(), "¥600.00");
    assert.equal(await pair("总充值金额").innerText(), "800.00");
    assert.deepEqual(writes, saleRequests);
    await id("start-sale").click();
    assert(!(await id("member").innerText()).includes("13900001234"));
    await page.getByRole("button", { name: "添加初级专业70分钟" }).click();
    await id("view-profile").click();
    await check("甲方测试");
    assert.deepEqual(writes, saleRequests);
    await id("start-sale").click();
    if (width <= 760) await id("mobile-cart").click();
    assert.equal(await id("sum").innerText(), "¥199.90");
    await id("send-code").click();
    await id("sms-code").waitFor();
    const smsRows = id("sms-history-rows");
    await id("sms-history-open").click();
    await smsRows.getByText("已受理 · 待回执").waitFor();
    assert.equal(await smsRows.locator("article").count(),1);
    assert((await smsRows.innerText()).includes("手机尾号 1234"));
    assert(!(await smsRows.innerText()).includes("13900001234"));
    assert(!(await smsRows.innerText()).includes("654321"));
    await smsRows.getByText("查询回执").click();
    await smsRows.getByText("已送达").waitFor();
    assert((await smsRows.innerText()).includes("验证码未验证"));
    assert(await id("sms-history-dialog").evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    await page.keyboard.press("Escape");
    await id("sms-history-dialog").waitFor({state:"hidden"});
    assert.equal(await smsRows.innerText(),"");
    assert.equal(await id("sum").innerText(), "¥199.90");
    await id("sms-code").fill("654321");
    await id("charge").click();
    await id("receipt").getByText("已扣款 ¥199.90").waitFor();
    await openLog();
    assert.equal(await logRows.locator("tr").count(),2);
    assert((await id("sms-log-scope").innerText()).includes("仅我发送"));
    assert(!(await logRows.innerText()).includes("13900001234"));
    assert(!(await logRows.innerText()).includes("654321"));
    await id("sms-log-tail").fill("0002");
    await logRows.getByText("卡尾号 0002").waitFor();
    assert.equal(await logRows.locator("tr").count(),1);
    await id("sms-log-delivery").selectOption("waiting");
    await logRows.getByText("查询回执").click();
    await id("sms-log-status").getByText(/已移出待回执/).waitFor();
    assert.equal(await logRows.locator("tr").count(),0);
    await id("sms-log-reset").click();
    await id("sms-log-count").getByText("共 2 条").waitFor();
    assert.equal(await logRows.getByText("已送达").count(),2);
    await id("sms-log-day").fill("2000-01-01");
    await id("sms-log-day").press("Tab");
    await id("sms-log-status").getByText(/没有符合条件/).waitFor();
    await id("tab-sale").click();
    assert.equal(await logRows.locator("tr").count(),0);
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
    await openLog();
    assert((await id("sms-log-scope").innerText()).includes("本店全部经手人"));
    assert.equal(await logRows.getByText("cashier").count(),2);
    await id("tab-history").click();
    await firstSms.getByText("已送达").waitFor();
    assert.equal(await id("history-rows").locator(".debit-sms").count(),2);
    assert.equal(await firstSms.locator(".debit-sms-line").count(),1);
    assert(await id("history-summary").isVisible());
    assert(await id("history-overview").isVisible());
    assert(await id("consumption").isVisible());
    await checkOverview();
    if (width >= 1080) {
      await id("history-jump").click();
      assert(await id("history-rows").evaluate(node => document.activeElement === node));
      const orders = id("history-rows").locator("article");
      assert(await orders.evaluateAll(nodes => nodes.every(node => node.scrollWidth <= node.clientWidth + 1)));
    }
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth+1));
    await id("tab-sale").click();
    await exactCard();
    assert.equal(await id("start-sale").isVisible(), false);
    await id("sms-history-open").click();
    await id("sms-history-scope").getByText(/本店全部经手人/).waitFor();
    await smsRows.getByText(/经手 cashier · 验证码已验证/).waitFor();
    assert.equal(await smsRows.locator("article").count(),1);
    await id("sms-history-refresh").click();
    await smsRows.getByText("已送达").waitFor();
    await id("sms-history-close").click();
    assert((await id("member-receipts").innerText()).includes("¥199.90"));
    assert.deepEqual(writes, [...saleRequests, ...saleRequests]);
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
