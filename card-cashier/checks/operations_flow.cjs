"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
const { chromium } = require("playwright");

async function verify(origin, width) {
  const browser = await chromium.launch({
    executablePath: process.env.CARD_TEST_BROWSER,
    headless: true,
  });
  let stage = "login";
  try {
    async function station() {
      const ctx = await browser.newContext({ viewport: { width, height: 850 } });
      await ctx.route("**/*", (r) =>
        new URL(r.request().url()).origin === origin ? r.continue() : r.abort(),
      );
      const p = await ctx.newPage();
      p.setDefaultTimeout(6500);
      await p.goto(origin + "/card/");
      return p;
    }
    const p = await station(),
      admin = await station(),
      errors = [];
    for (const page of [p, admin]) page.on("pageerror", (err) => errors.push(err.message));
    const id = (page, key) => page.locator("#" + key);
    const btn = (page, name) => page.getByRole("button", { name, exact: true });
    const waitText = (loc, text) => loc.getByText(text, { exact: false }).first().waitFor();
    const cp = (key) => id(p, key),
      ap = (key) => id(admin, key);
    async function shot(page, name) {
      stage = name;
      assert(
        await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1),
        "overflow on " + name,
      );
      if (process.env.CARD_AUDIT_SHOTS)
        await page.screenshot({
          path: path.join(process.env.CARD_AUDIT_SHOTS, width + "-" + name + ".png"),
          fullPage: true,
        });
    }
    async function login(page, role, pass = "synthetic-credential") {
      await id(page, "username").fill(role);
      await id(page, "password").fill(pass);
      await id(page, "password").press("Enter");
    }
    async function pick() {
      await cp("card-no").fill("000010001");
      await cp("card-no").press("Enter");
      await cp("member-profile").waitFor();
      await cp("start-sale").click();
    }
    async function service(name) {
      await btn(p, name).click();
    }
    async function checkout() {
      if (width <= 760) await cp("mobile-cart").click();
    }
    async function enterCode() {
      await cp("send-code").click();
      await cp("sms-code").fill("654321");
    }
    async function openCorrection() {
      await cp("tab-history").click();
      await cp("history-rows").locator(".order-toggle").click();
      await cp("history-rows").getByRole("button", { name: "申请更正", exact: true }).click();
      await cp("correction").waitFor();
    }
    async function addLine(sku) {
      await cp("change-add-sku").selectOption(sku);
      await cp("change-add").click();
    }
    async function submitChange(reason) {
      await cp("change-reason").fill(reason);
      await cp("send-change").click();
      await cp("requests").waitFor();
      await cp("request-rows")
        .getByText(/待处理/)
        .first()
        .waitFor();
    }
    async function nextReview() {
      await ap("tab-requests").click();
      if ((await ap("pending-only").getAttribute("aria-pressed")) !== "true")
        await ap("pending-only").click();
      const row = ap("request-rows").locator("article").first();
      await row.locator("textarea").waitFor();
      return row;
    }
    await shot(p, "login");
    await login(p, "cashier", "mistyped-synthetic-password");
    await cp("login-status").waitFor();
    await p.route(
      "**/api/catalog",
      (r) => r.fulfill({ status: 503, json: { error: "测试临时不可用" } }),
      { times: 1 },
    );
    await login(p, "cashier");
    await cp("retry-session").waitFor();
    await cp("retry-session").click();
    await cp("card-no").waitFor();
    await shot(p, "lookup");
    await cp("card-no").fill("999990000");
    await cp("card-no").press("Enter");
    await waitText(cp("matches"), "未查到主卡");
    await cp("card-no").fill("1234");
    await cp("matches").getByRole("button").nth(1).waitFor();
    await shot(p, "candidates");
    await pick();
    await shot(p, "menu");
    await service("添加空乘SPA100分钟");
    await checkout();
    assert((await cp("shortfall").innerText()).includes("199.90"));
    assert.equal(await cp("send-code").isVisible(), false);
    await service("减少空乘SPA100分钟份数");
    await service("添加初级专业90分钟");
    await checkout();
    await service("增加初级专业90分钟加钟次数");
    assert.equal(await cp("sum").innerText(), "¥359.80");
    await service("减少初级专业90分钟加钟次数");
    await shot(p, "checkout");
    await enterCode();
    await shot(p, "sms");
    await cp("sms-code").fill("000000");
    await cp("charge").click();
    await waitText(cp("checkout"), "短信验证码有误");
    await p.route("**/api/debits", (r) => r.abort(), { times: 1 });
    await cp("sms-code").fill("654321");
    await cp("charge").click();
    await cp("close-order").waitFor();
    await cp("view-profile").click();
    await cp("profile-recover").click();
    await waitText(cp("profile-status").locator(".."), "暂未查到扣款记录");
    await shot(p, "uncertain");
    p.once("dialog", (dialog) => dialog.accept());
    await cp("profile-close").click();
    await cp("card-no").waitFor();
    await waitText(p.locator("main"), "未入账单已结束");
    await pick();
    await p.getByRole("button", { name: "添加初级专业90分钟", exact: true }).click();
    await checkout();
    await enterCode();
    await p.route(
      "**/api/debits",
      async (r) => {
        await r.fetch();
        await r.abort();
      },
      { times: 1 },
    );
    await cp("charge").click();
    await cp("recover").waitFor();
    await p.reload();
    await waitText(cp("receipt"), "已扣款 ¥259.90");
    await cp("receipt").locator("summary").click();
    await waitText(cp("receipt"), "初级专业 90分钟");
    await shot(p, "receipt");
    await cp("tab-history").click();
    await cp("history-rows").locator("article").waitFor();
    await p.route(
      "**/api/history?*",
      (r) => r.fulfill({ status: 503, json: { error: "测试记录暂不可用" } }),
      { times: 1 },
    );
    await cp("history-query").fill("99999");
    await cp("history-query").press("Enter");
    await cp("history-retry").waitFor();
    assert.equal(await cp("history-rows").locator("article").count(), 0);
    await cp("history-retry").click();
    await waitText(cp("history-rows"), "未找到这笔扣款记录");
    await cp("history-reset").click();
    await cp("history-rows").locator(".order-toggle").first().click();
    assert(
      await cp("history-rows")
        .locator("details")
        .first()
        .evaluate((node) => node.open),
    );
    await shot(p, "history");
    await openCorrection();
    await cp("change-reason").fill("项目录错");
    assert(await cp("send-change").isDisabled());
    await service("减少初级专业90分钟份数");
    await addLine("advanced70");
    p.once("dialog", (dialog) => dialog.dismiss());
    await cp("tab-sale").click();
    assert(await cp("correction").isVisible());
    await shot(p, "correction");
    await submitChange("同价项目记错");
    await shot(p, "cashier-requests");
    await cp("tab-history").click();
    await waitText(cp("history-rows"), "待审核");
    await cp("history-rows")
      .getByRole("button", { name: /更正申请 .* 待审核/ })
      .click();
    await waitText(cp("request-rows"), "同价项目记错");
    await cp("request-rows").getByRole("button", { name: "查看原单 1" }).click();
    await p.locator('#history-print[href$="id=1"]').waitFor();
    await cp("history-rows").locator(".order-toggle").click();
    assert.equal(await cp("history-rows").getByRole("button", { name: "申请更正" }).count(), 0);
    await login(admin, "admin");
    await ap("overview-requests").click();
    await ap("request-rows").locator("article").first().waitFor();
    await ap("tab-manual").click();
    await ap("legacy-manual").locator(":scope > summary").click();
    await waitText(ap("manual-rows"), "原申请未扣款");
    assert.equal(await ap("manual-rows").getByRole("button", { name: /批准并扣款|驳回申请/ }).count(), 0);
    await ap("tab-requests").click();
    await ap("request-rows").locator("article").first().waitFor();
    // Keep a second, unsent editor on screen while the real fixture decision is posted.
    await admin.route(
      "**/api/requests?pending=1",
      async (route) => {
        const res = await route.fetch();
        const list = await res.json();
        list.items.push({ ...list.items[0], id: 9000 });
        await route.fulfill({ response: res, json: list });
      },
      { times: 1 },
    );
    let row = await nextReview();
    await btn(row, "批准更正").click();
    await waitText(row, "至少两个字");
    await row.locator("textarea").fill("核对同价项目");
    admin.once("dialog", (dialog) => dialog.dismiss());
    await ap("all-requests").click();
    assert.equal(await row.locator("textarea").inputValue(), "核对同价项目");
    const secondNote = ap("request-rows").locator('[data-request-id="9000"] textarea');
    await secondNote.fill("另一条申请还在核对");
    await btn(row, "批准更正").click();
    await ap("request-rows").locator('[data-request-id="1"]').waitFor({ state: "detached" });
    assert.equal(await secondNote.inputValue(), "另一条申请还在核对");
    await secondNote.fill("");
    await ap("tab-requests").click();
    await waitText(ap("request-rows"), "没有待处理的申请");
    await openCorrection();
    assert(await btn(p, "增加高级国医70分钟份数").isVisible());
    await addLine("feet");
    await submitChange("现场漏录修脚");
    row = await nextReview();
    await row.locator("textarea").fill("已与顾客核对差额");
    await btn(row, "批准并补扣 ¥79.90").click();
    await waitText(row, "请先获取");
    await btn(row, "发送补扣验证码").click();
    await waitText(row, "¥340.10 到 ¥260.20");
    await row.locator("input").fill("654321");
    await shot(admin, "approval");
    await admin.route(
      "**/api/review",
      async (r) => {
        await r.fetch();
        await r.abort();
      },
      { times: 1 },
    );
    await btn(row, "批准并补扣 ¥79.90").click();
    await btn(row, "重新核对申请状态").click();
    await waitText(ap("request-rows"), "没有待处理的申请");
    await ap("all-requests").click();
    await waitText(ap("request-rows"), "补扣单");
    await waitText(ap("request-rows"), "处理人 admin");
    await openCorrection();
    await service("减少高级国医70分钟份数");
    await service("减少修脚30分钟份数");
    await waitText(cp("correction"), "整单误记");
    await submitChange("整单归属有误请核查");
    row = await nextReview();
    assert(
      await row
        .locator("details")
        .first()
        .evaluate((node) => node.open),
    );
    assert((await row.innerText()).includes("高级国医 70分钟"));
    assert(await btn(row, "批准并退回 ¥339.80").isVisible());
    await row.locator("textarea").fill("整单已登记人工核查");
    await btn(row, "登记核查结果").click();
    await waitText(ap("request-rows"), "没有待处理的申请");
    await openCorrection();
    await addLine("feet");
    await submitChange("核查额外修脚");
    row = await nextReview();
    await row.locator("textarea").fill("现场记录不符");
    await btn(row, "驳回").click();
    await waitText(ap("request-rows"), "没有待处理的申请");
    await ap("all-requests").click();
    await waitText(ap("request-rows"), "已驳回");
    await ap("tab-sale").click();
    await ap("card-no").fill("000010001");
    await ap("card-no").press("Enter");
    await ap("member-profile").waitFor();
    await ap("refresh-member").click();
    await admin.waitForFunction(() => !document.getElementById("refresh-member").disabled);
    await waitText(ap("member"), "¥260.20");
    assert.equal(await ap("start-sale").isVisible(), false);
    await shot(admin, "member-details");
    await ap("show-password").click();
    await ap("new-pass").fill("unused-synthetic-value");
    await ap("cancel-password").click();
    await ap("member-profile").waitFor();
    await ap("show-password").click();
    assert.equal(await ap("new-pass").inputValue(), "");
    await ap("old-pass").fill("synthetic-credential");
    await ap("new-pass").fill("new-synthetic-password");
    await ap("confirm-pass").fill("different-synthetic");
    await ap("confirm-pass").press("Enter");
    await waitText(ap("password-panel"), "两次新密码不一致");
    await shot(admin, "password");
    await ap("confirm-pass").fill("new-synthetic-password");
    await ap("confirm-pass").press("Enter");
    await ap("login-screen").waitFor();
    await login(admin, "admin", "new-synthetic-password");
    await ap("account").waitFor();
    const second = await admin.context().newPage();
    await second.goto(origin + "/card/");
    await id(second, "account").waitFor();
    await id(second, "logout").click();
    await ap("login-screen").waitFor();
    assert.equal(await ap("member").textContent(), "");
    await shot(admin, "signed-out");
    assert.deepEqual(errors, []);
    console.log(
      width +
        "px PASS: both roles, all pages, recovery, four review outcomes, password and shared-browser handoff.",
    );
  } catch (err) {
    throw new Error(stage + ": " + (err.stack || err));
  } finally {
    await browser.close();
  }
}
verify(process.argv[2], Number(process.argv[3])).catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
