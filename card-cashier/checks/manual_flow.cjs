"use strict";
const assert = require("node:assert/strict");
const path = require("node:path");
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
    async function checkLayout(page, name) {
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
      if (width <= 420) {
        const nav = page.locator("#workspace-nav button");
        const positions = await nav.evaluateAll((buttons) =>
          buttons.map((b) => b.getBoundingClientRect().y),
        );
        assert(
          positions[0] === positions[1] &&
            positions[2] === positions[3] &&
            positions[2] > positions[0],
        );
      }
      if (process.env.CARD_AUDIT_SHOTS)
        await page.screenshot({
          path: path.join(process.env.CARD_AUDIT_SHOTS, width + "-" + name + ".png"),
          fullPage: true,
        });
    }
    await till.locator("#recent-rows").getByText("暂无扣款记录").waitFor();
    await till.getByRole("button", { name: "人工核验", exact: true }).click();
    await till.getByRole("button", { name: "发起人工核验" }).click();
    await till.locator("#card-no").fill("000010002");
    await till.locator("#card-no").press("Enter");
    await till.locator("#start-sale").click();
    await till.getByRole("button", { name: "添加初级专业70分钟", exact: true }).click();
    await till.getByRole("button", { name: "添加修脚30分钟", exact: true }).click();
    if (width <= 760) await till.locator("#mobile-cart").click();
    await till.getByRole("button", { name: "增加初级专业70分钟加钟次数" }).click();
    assert(await till.locator("#manual-evidence").evaluate((node) => node.open));
    async function provideEvidence() {
      await till.locator("#evidence-type").selectOption("topup");
      await till.locator("#evidence-ref").fill("Synthetic receipt 73");
      await till.locator("#evidence-shown").check();
      await till.locator("#submit-manual").click();
    }
    await till.route(
      "**/api/manual-sales",
      async (route) => {
        await route.fetch();
        await route.abort();
      },
      { times: 1 },
    );
    await provideEvidence();
    await till.getByRole("button", { name: "查看人工核验申请" }).waitFor();
    await till.locator("#submit-manual").click();
    await till.locator("#manual-rows").getByText("申请 1 · 待核验 · 尚未扣款").waitFor();
    assert.equal(await till.locator("#manual-rows").getByRole("link").count(), 0);
    await admin.locator("#tab-manual").click();
    const first = admin.locator("[data-manual-id='1']");
    assert(await first.getByRole("button", { name: "驳回申请" }).isDisabled());
    await first.locator("textarea").fill("凭证日期需重新核对");
    await first.getByRole("button", { name: "驳回申请" }).click();
    await first.getByText("申请 1 · 已驳回 · 未扣款").waitFor();
    await till.locator("#manual-refresh").click();
    await till
      .locator("#manual-rows")
      .getByText(/凭证日期需重新核对/)
      .waitFor();
    async function reopen() {
      await till.getByRole("button", { name: "重新办理本单" }).click();
      await till.locator("#sale-layout").waitFor();
      if (width <= 760) await till.locator("#mobile-cart").click();
      assert.equal(await till.locator("#sum").innerText(), "¥379.70");
      if ((await till.locator("#manual-evidence").getAttribute("open")) === null)
        await till.locator("#manual-evidence summary").click();
      assert.equal(await till.locator("#evidence-ref").inputValue(), "");
      assert.equal(await till.locator("#evidence-shown").isChecked(), false);
      await provideEvidence();
    }
    await reopen();
    const second = till.locator("[data-manual-id='2']");
    till.once("dialog", (dialog) => dialog.accept());
    await second.getByRole("button", { name: "撤回申请" }).click();
    await second.getByText(/已撤回/).waitFor();
    await reopen();
    await till.locator("[data-manual-id='3']").getByText(/待核验 · 尚未扣款/).waitFor();
    await admin.locator("#manual-refresh").click();
    const row = admin.locator("[data-manual-id='3']");
    await row.getByRole("button", { name: "查看原店档案" }).click();
    await row.getByText("乙方测试", { exact: true }).waitFor();
    await checkLayout(admin, "manual-review");
    await row.locator("textarea").fill("Matched synthetic original charge slip");
    await row.getByRole("checkbox").check();
    await row.getByRole("button", { name: "批准并扣款 ¥379.70" }).click();
    await row.getByText("申请 3 · 已批准并扣款").waitFor();
    await printed(admin, row.getByRole("link", { name: "打印小票" }), "¥220.30");
    await till.locator("#manual-refresh").click();
    await till.locator("#manual-rows").getByText("已入账 · 收银单 1").waitFor();
    assert(await till.evaluate(() => document.documentElement.scrollWidth <= innerWidth + 1));
    await till.locator("#manual-rows").getByRole("button", { name: "查看扣款记录" }).click();
    await till.locator('#history-print[href$="id=1"]').waitFor();
    await till
      .locator("#history-rows")
      .getByText(/初级专业 70分钟/)
      .waitFor();
    await till.locator("#history-rows").getByRole("button", { name: "查看人工核验 3" }).click();
    await till
      .locator("#manual-rows")
      .getByText(/已批准并扣款/)
      .waitFor();
    await till.locator("#tab-sale").click();
    await till.locator("#recent-rows").getByText("扣款 ¥379.70").waitFor();
    await checkLayout(till, "recent-records");
    await till.locator("#recent-all").click();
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
    async function startCorrection() {
      await till.locator("#tab-requests").click();
      await till.getByRole("button", { name: "选择原单申请更正" }).click();
      await till
        .locator("#history-rows")
        .getByRole("button", { name: "申请更正", exact: true })
        .click();
      await till.getByRole("button", { name: "增加修脚30分钟份数" }).click();
      await till.locator("#change-reason").fill("一份修脚漏录");
    }
    await startCorrection();
    await till.route(
      "**/api/requests",
      async (route) => {
        await route.fetch();
        await route.abort();
      },
      { times: 1 },
    );
    await till.locator("#send-change").click();
    await till.getByRole("button", { name: "查看原单及申请状态" }).waitFor();
    await till.locator("#send-change").click();
    const change = till.locator('[data-request-id="1"]');
    await change.getByText(/等待管理员审核/).waitFor();
    till.once("dialog", (dialog) => dialog.accept());
    await change.getByRole("button", { name: "撤回更正申请" }).click();
    await change.getByText(/申请 1 · 已撤回/).waitFor();
    await startCorrection();
    await till.locator("#send-change").click();
    await till.locator('[data-request-id="2"]').getByText(/等待管理员审核/).waitFor();
    await admin.locator("#tab-requests").click();
    const pending = admin.locator('[data-request-id="2"]');
    await pending.getByText(/暂不能短信补扣/).waitFor();
    assert.equal(await pending.getByText(/申请金额低于已扣金额/).count(), 0);
    await checkLayout(admin, "manual-correction");
    assert.equal(
      await pending.getByRole("button", { name: /发送补扣验证码|批准并补扣/ }).count(),
      0,
    );
    await pending.locator("textarea").fill("已核对凭证，本单登记核查");
    await pending.getByRole("button", { name: "登记核查结果" }).click();
    await pending.waitFor({ state: "detached" });
    await till.locator("#request-refresh").click();
    const decided = till.locator('[data-request-id="2"]');
    await decided.getByText(/已登记核查结果/).waitFor();
    await decided.getByRole("button", { name: "查看原单 1" }).click();
    await till
      .locator("#history-rows")
      .getByText(/扣后 ¥220.30/)
      .waitFor();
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
