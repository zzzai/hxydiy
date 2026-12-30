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
        const nav = page.locator("#workspace-nav button:visible");
        const positions = await nav.evaluateAll((buttons) =>
          buttons.map((b) => b.getBoundingClientRect().y),
        );
        const ids = await nav.evaluateAll(buttons => buttons.map(b => b.id));
        const shared = ["tab-sale", "tab-history", "tab-sms-log"];
        assert.deepEqual(ids, page === admin ? ["tab-overview", ...shared, "tab-manual", "tab-requests"] : shared);
        assert(await nav.evaluateAll(buttons => buttons.every(b => b.scrollWidth <= b.clientWidth + 1)));
        const columns = page === admin ? 2 : 3;
        for (let i = 1; i < positions.length; i++) {
          if (i % columns) assert.equal(positions[i], positions[i - 1]);
          else assert(positions[i] > positions[i - 1]);
        }
      }
      if (process.env.CARD_AUDIT_SHOTS)
        await page.screenshot({
          path: path.join(process.env.CARD_AUDIT_SHOTS, width + "-" + name + ".png"),
          fullPage: true,
        });
    }
    await till.locator("#recent-rows").getByText("暂无扣款记录").waitFor();
    await till.locator("#tab-history").click();
    await till.locator("#history-claims").click();
    await till.locator("#manual-start").click();
    await till.locator("#card-no").fill("000010002");
    await till.locator("#card-no").press("Enter");
    await till.locator("#start-sale").click();
    const phoneClaim = process.argv[4] === "claim_phone_flow";
    if (!phoneClaim)
      await till.getByRole("button", { name: "添加初级专业70分钟", exact: true }).click();
    await till.getByRole("button", { name: "添加修脚30分钟", exact: true }).click();
    if (width <= 760) await till.locator("#mobile-cart").click();
    if (!phoneClaim) await till.getByRole("button", { name: "增加初级专业70分钟加钟次数" }).click();
    await till.locator("#checkout-claim").click();
    if (phoneClaim) {
      await till.locator("#claim-basis").selectOption("records");
      await till.locator("#claim-date").fill("2023-01-03");
      await till.locator("#claim-total").fill("800.00");
      await till.locator("#claim-phone").fill("13955556666");
      await till.locator("#claim-present").check();
      await till.locator("#claim-code-send").click();
      await till
        .locator("#claim-status")
        .getByText(/接收号码尾号 6666/)
        .waitFor();
      await till.locator("#claim-code").fill("654321");
      await till.locator("#claim-submit").click();
      await till
        .locator("#claim-status")
        .getByText(/已认领/)
        .waitFor();
      await till.locator("#start-sale").click();
      if (width <= 760) await till.locator("#mobile-cart").click();
      assert.equal(await till.locator("#sum").innerText(), "¥79.90");
      await till.locator("#send-code").click();
      await till
        .locator("#sms-instruction")
        .getByText(/接收号码尾号 6666/)
        .waitFor();
      await till.locator("#sms-code").fill("654321");
      await till.locator("#charge").click();
      await till.locator("#receipt").getByText("已扣款 ¥79.90").waitFor();
      await till.locator("#card-no").fill("13955556666");
      await till.locator("#card-no").press("Enter");
      await till
        .locator("#member")
        .getByText(/520.10/)
        .waitFor();
      await checkLayout(till, "claimed-mobile");
      console.log(
        width + "px PASS: new phone enrollment, independent sale SMS and new phone lookup.",
      );
      return;
    }
    await till.locator("#claim-basis").selectOption("exception");
    await till.locator("#claim-method").selectOption("inquiry");
    await till.locator("#claim-note").fill("到店顾客希望核对旧卡记录");
    await till.locator("#claim-present").check();
    await till.locator("#claim-submit").click();
    await till
      .locator("#claim-status")
      .getByText(/认领单 1 · 待管理员核对/)
      .waitFor();
    await admin.locator("#tab-manual").click();
    const first = admin.locator("[data-claim-id='1']");
    await first.getByRole("button", { name: "查看新店保存的原卡资料" }).click();
    await first.getByText("乙方测试", { exact: true }).waitFor();
    await first.locator("textarea").fill("已和到店顾客核对，回来时可办理认领");
    await first.getByRole("button", { name: "完成跟进" }).click();
    await first.waitFor({ state: "detached" });
    await admin.locator("#claims-rows").getByText("没有待处理的认领。").waitFor();
    await till.locator("#tab-history").click();
    await till.locator("#history-claims").click();
    await till.locator("[data-claim-id='1']").getByRole("button", { name: "回到本卡办理" }).click();
    await till.locator("#claim-basis").selectOption("exception");
    await till.locator("#claim-note").fill("顾客到店核对，请管理员复核");
    await till.locator("#claim-method").selectOption("pin");
    await till.locator("#claim-present").check();
    await till.locator("#claim-pin").fill("846203");
    await till.locator("#claim-pin-again").fill("846203");
    await checkLayout(till, "claim-enrollment");
    await till.route(
      "**/api/claims",
      async (route) => {
        await route.fetch();
        await route.abort();
      },
      { times: 1 },
    );
    await till.locator("#claim-submit").click();
    await till
      .locator("#claim-status")
      .getByText(/网络中断/)
      .waitFor();
    await till.locator("#claim-submit").click();
    await till
      .locator("#claim-status")
      .getByText(/认领单 2 · 待管理员核对/)
      .waitFor();
    await admin.locator("#claims-refresh").click();
    const row = admin.locator("[data-claim-id='2']");
    const approve = row.getByRole("button", { name: "确认归属并开通" });
    assert(await approve.isDisabled());
    await row.getByRole("button", { name: "查看新店保存的原卡资料" }).click();
    await row.getByText("乙方测试", { exact: true }).waitFor();
    await checkLayout(admin, "claim-review");
    await row.locator("textarea").fill("已独立核对到店顾客与新店保存的原卡资料");
    await approve.click();
    await row.waitFor({ state: "detached" });
    await till.locator("#tab-history").click();
    await till.locator("#history-claims").click();
    await till.locator("[data-claim-id='2']").getByRole("button", { name: "回到本卡收银" }).click();
    if (width <= 760) await till.locator("#mobile-cart").click();
    assert.equal(await till.locator("#sum").innerText(), "¥379.70");
    await till.locator("#send-code").click();
    assert.equal(await till.locator("#sms-code").getAttribute("type"), "password");
    await till.locator("#sms-code").fill("846203");
    await till.locator("#charge").click();
    await till.locator("#receipt").getByText("已扣款 ¥379.70").waitFor();
    await printed(
      till,
      till.locator("#receipt").getByRole("link", { name: "打印小票" }),
      "消费密码",
    );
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
    assert(csv.includes("消费密码") && csv.includes("379.70") && csv.includes("220.30"));
    assert(!csv.includes("Synthetic receipt 73"));
    async function startCorrection() {
      await till.locator("#tab-history").click();
      await till.locator("#history-requests").click();
      await till.getByRole("button", { name: "选择原单申请更正" }).click();
      await till.locator("#history-rows .order-toggle").click();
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
    await till
      .locator('[data-request-id="2"]')
      .getByText(/等待管理员审核/)
      .waitFor();
    await admin.locator("#tab-requests").click();
    const pending = admin.locator('[data-request-id="2"]');
    await pending.locator("textarea").fill("已核对遗漏的小项和顾客确认的补扣金额");
    await checkLayout(admin, "pin-correction");
    const pin = pending.locator('input[type="password"]');
    const topup = pending.getByRole("button", { name: "批准并补扣 ¥79.90" });
    await pin.fill("000000");
    await topup.click();
    await pending.getByText(/消费密码不正确/).waitFor();
    await pin.fill("846203");
    await topup.click();
    await pending.waitFor({ state: "detached" });
    await till.locator("#request-refresh").click();
    const decided = till.locator('[data-request-id="2"]');
    await decided.getByText(/补扣单 2/).waitFor();
    await decided.getByRole("button", { name: "查看原单 1" }).click();
    await till
      .locator("#history-rows")
      .getByText(/扣后 ¥220.30/)
      .waitFor();
    console.log(
      width +
        "px PASS: claim review, customer PIN sale, receipt and statement print, CSV and approved supplement.",
    );
  } finally {
    await browser.close();
  }
}
run(process.argv[2], Number(process.argv[3])).catch((e) => {
  console.error(e);
  process.exitCode = 1;
});
