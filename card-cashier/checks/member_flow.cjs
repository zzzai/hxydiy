"use strict";
const assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const path = require("node:path");
const { chromium } = require("playwright");

async function checkReceiptLayout(page, width) {
  const list = page.locator("#history-rows");
  const rows = list.locator("article.record");
  let registered = false;
  let historical = false;
  await page.route("**/sample-slip.svg", route => route.fulfill({
    contentType: "image/svg+xml",
    body: '<svg xmlns="http://www.w3.org/2000/svg" width="42" height="56" viewBox="0 0 42 56"><rect width="42" height="56" fill="#f3efe8"/><path stroke="#847b73" stroke-width="2" d="M9 8h24M5 14h32M5 20h32M5 26h32M5 32h32M5 39h32M24 46h13"/></svg>',
  }));
  await page.route(/\/api\/history(?:\?.*)?$/, async route => {
    const response = await route.fetch();
    const data = await response.json();
    data.items.forEach((x, index) => {
      const bill = String(900002 - index);
      const day = x.at.slice(0, 10);
      const extra = index ? 5800 : 0;
      const paper = {
        kind: "store", title: "门店结账单 " + bill, bill, day, room: "808", hand_tag: "6026",
        technician_text: "501", line_paid_sum: x.amount + extra,
        tenders: [{label: "会员卡", amount: x.amount}],
        lines: [{name: "初级专业", minutes: 70, tech: "501", mode: "排", paid: 19990}],
      };
      if (index) {
        paper.tenders.push({label: "扫码支付", amount: extra});
        paper.lines.push(
          {name: "初级专业", minutes: 30, tech: "501", mode: "加", paid: 9990},
          {name: "修脚", minutes: 30, tech: "501", mode: "排", paid: 7990},
          {name: "水果拼盘", mode: "商品", paid: extra},
          {name: "大麦茶", mode: "商品", paid: 0},
        );
      }
      x.ticket = {store: "示例门店", business_day: day, bill};
      if (!index) {
        paper.preview = true;
        paper.title = "门店预览单";
        paper.bill = "";
      }
      x.has_receipt_image = true;
      x.receipt_image_url = "/sample-slip.svg";
      x.receipt_insight = {
        current: true,
        papers: [paper, {kind: "card", title: "尊享卡消费小票", local_id: x.id, tail: x.tail, card_paid: x.amount}],
        fields: [
          {label: "结账单号", status: "match", ticket: bill},
          {label: "手牌", status: "match", ticket: "6026"},
          {label: "房间", status: "match", ticket: "808"},
          {label: "技师", status: "match", ticket: "501"},
          {label: "付款门店", status: "record_only", recorded: "示例门店"},
          {label: "消费日期", status: "match", ticket: day},
        ],
      };
      if (index && !registered) x.receipt_issue = "票面实收与本单项目金额不符，请核对分扣或另收。";
      if (index && registered) {
        x.external_paid = extra;
        x.reviewed = true;
        x.receipt_review = {ids: [x.id], lines: [], source: "AI 识别", automatic: true,
          entry_notice: "录入差异 · 小票加钟 1 次，收银录入 1 条自定义「加钟」。"};
        x.receipt_insight.fields[2] = {label: "房间", status: "diff", ticket: "808", recorded: "809"};
        if (historical) {
          x.external_paid = 0;
          x.receipt_review = {ids: [x.id], lines: [], source: "历史复核", outside: extra};
          x.receipt_insight.reviewed_extra = extra;
        }
      }
    });
    await route.fulfill({response, json: data});
  }, {times: 3});
  await page.locator("#history-query").press("Enter");
  const disclosures = list.locator(".receipt-insight");
  await disclosures.nth(1).waitFor({state: "attached"});
  await page.waitForFunction(() => [...document.querySelectorAll("#history-rows img")].every(img => img.naturalWidth));
  assert.equal(await list.locator(".receipt-insight[open]").count(), 0);
  assert.equal(await list.locator(".debit-panels:visible").count(), 0);
  await rows.first().locator(".order-toggle").press("Enter");
  assert.equal(await list.locator(".receipt-insight[open]:visible").count(), 1);
  assert.equal(await list.locator(".comparison-amounts:visible").count(), 0);
  assert.equal(await list.locator(".ticket-audit progress").count(), 1);
  assert.equal(await list.locator(".ticket-audit progress:visible").count(), 0);
  await rows.first().locator(".order-toggle").press("Space");
  const first = await rows.first().boundingBox();
  const actions = rows.nth(1).locator(".record-actions");
  const position = () => actions.evaluate(el => el.getBoundingClientRect().top - el.closest("article").getBoundingClientRect().top);
  await rows.nth(1).locator(".debit-order").click();
  await rows.nth(1).getByText("短信记录", {exact:true}).click();
  assert.equal(await rows.nth(1).locator(".order-messages time:visible").count(), 1);
  const anchor = await position();
  await disclosures.nth(1).locator("summary").first().click();
  assert.equal(await position(), anchor);
  assert.equal((await rows.first().boundingBox()).height, first.height);
  assert((await rows.nth(1).boundingBox()).y >= (await rows.first().boundingBox()).y + first.height - 1);
  assert.equal(await list.locator(".insight-card:visible").count(), 1);
  assert.deepEqual(await list.locator(".comparison-amounts:visible b").allTextContents(), ["¥437.70", "¥379.70", "¥58.00"]);
  assert.deepEqual(await list.locator(".ticket-audit progress:visible").evaluate(bar => [bar.value, bar.max]), [37970,43770]);
  assert.equal(await list.locator(".paper-items:visible tbody tr").count(), 5);
  assert.equal(await list.locator(".debit-sms:visible").count(), 2);
  assert(await rows.evaluateAll(nodes => nodes.every(node => node.scrollWidth <= node.clientWidth + 1)));
  if (process.env.CARD_AUDIT_SHOTS) {
    const file = path.join(process.env.CARD_AUDIT_SHOTS, width + "-paired.png");
    require("node:fs").mkdirSync(process.env.CARD_AUDIT_SHOTS, {recursive: true});
    await list.screenshot({path: file});
  }
  await rows.nth(1).getByText("原始项目明细", {exact:true}).click();
  assert.equal(await list.locator(".receipt-insight[open]").count(), 0);
  assert.equal(await list.locator(".debit-meta:visible").count(), 1);
  await rows.nth(1).locator(".order-toggle").click();
  assert.equal(await list.locator(".debit-panels:visible").count(), 0);

  registered = true;
  await page.locator("#history-query").press("Enter");
  const row = rows.nth(1);
  await row.getByText("组合支付 · 金额一致").waitFor();
  assert.equal(await row.getByText(/录入差异.*小票加钟/).isVisible(), true);
  assert.equal(await row.getByText(/请核对房间.*808.*809/).isVisible(), true);
  assert.equal(await row.locator(".debit-panels:visible").count(), 0);
  await row.locator(".order-toggle").click();
  const summary = row.locator(".receipt-insight > summary");
  if (!await row.locator(".comparison-amounts").isVisible()) await summary.click();
  assert.deepEqual(await row.locator(".comparison-amounts:visible b").allTextContents(),
    ["¥437.70", "¥379.70", "¥58.00", "¥0.00"]);
  assert.equal(await row.locator(".comparison-amounts.has-gap").count(), 0);
  assert(await rows.evaluateAll(nodes => nodes.every(node => node.scrollWidth <= node.clientWidth + 1)));

  historical = true;
  await page.locator("#history-query").press("Enter");
  await row.getByText("复核补记另收 ¥58.00", {exact: true}).waitFor();
  assert.equal(await row.getByText("组合支付 · 金额一致").isVisible(), true);
  assert.equal(await row.locator(".comparison-amounts.has-gap").count(), 0);
  assert.deepEqual(await row.locator(".comparison-amounts b").allTextContents(),
    ["¥437.70", "¥379.70", "¥58.00", "¥0.00"]);
}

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
    assert(await page.locator(".wordmark").evaluate(image => image.naturalWidth > 0));
    await login("cashier");
    assert(await page.locator(".brand-logo").evaluate(image => image.naturalWidth > 0));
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
    const uploadButton = page.getByRole("button", {name:"上传小票", exact:true});
    assert.equal(await uploadButton.count(), 0);
    assert.equal(await id("phone-required").isVisible(), false);
    assert.equal(await id("sum").innerText(), "¥379.70");
    assert.equal(await id("after").innerText(), "¥220.30");
    assert.equal(await id("basket").locator(".cart-row").count(), 2);
    assert.deepEqual(writes, []);
    assert(await id("receipt-reminder").isHidden());
    for (const missing of [2, 3, 4, 3, 2, 4]) {
      await page.route("**/api/pending-counts?receipts=1", async route => {
        const response = await route.fetch();
        const data = await response.json();
        assert.equal(data.receipts.threshold, 3);
        await route.fulfill({response, json: {...data, receipts: {...data.receipts, missing}}});
      }, {times: 1});
      await page.evaluate(() => document.dispatchEvent(new Event("visibilitychange")));
      await id("receipt-reminder").getByText(new RegExp("你有 " + missing + " 张小票待补")).waitFor();
      assert.equal(await id("receipt-reminder-open").isVisible(), true);
      const urgent = missing >= 3;
      const notice = "你有 " + missing + " 张小票待补" +
        (urgent ? "。请及时补小票，超过3张小票缺少将无法收银。" : "");
      assert.equal(await id("receipt-reminder-text").innerText(), notice);
      assert.equal(await id("receipt-reminder").evaluate(node => node.classList.contains("urgent")), urgent);
      const color = await id("receipt-reminder-text").evaluate(node => getComputedStyle(node).color);
      assert.equal(color === "rgb(194, 43, 36)", urgent);
      assert.equal(await id("send-code").isEnabled(), true);
      assert.equal(await id("admin-manual-open").isEnabled(), true);
    }
    // A dismissed voucher draft must not attach its bill or photo to an SMS sale.
    assert.equal(await page.getByText("更多操作", {exact:true}).count(), 0);
    await id("admin-manual-open").click();
    await id("ticket-store").fill("测试门店");
    await id("admin-evidence-ref").fill("DRAFT-1");
    await id("ticket-total").fill("1.00");
    await id("admin-receipt-file").setInputFiles({name:"draft.png", mimeType:"image/png",
      buffer:Buffer.from([137,80,78,71,13,10,26,10,12])});
    await id("admin-scan-status").getByText(/照片已上传/).waitFor();
    await id("admin-manual-close").click();
    assert(await id("ticket-fields").isHidden());
    const sending = page.waitForRequest("**/api/debit-code");
    await id("send-code").click();
    assert.equal((await sending).postDataJSON().ticket, undefined);
    await id("sms-code").fill("654321");
    const posting = page.waitForRequest("**/api/debits");
    await id("charge").click();
    assert.equal((await posting).postDataJSON().ticket, undefined);
    await id("receipt").getByText("已扣款 ¥379.70").waitFor();
    assert.equal(await id("receipt").locator(".receipt-preview").count(), 0);
    assert(await uploadButton.isVisible());
    await id("receipt-reminder").getByText(/你有 1 张小票待补/).waitFor();
    await id("receipt-reminder-open").click();
    await id("history-pending-receipt").evaluate(node => {
      if (node.getAttribute("aria-pressed") !== "true") throw new Error("Missing receipt filter inactive");
    });
    const firstSms = page.locator('[data-receipt-id="1"] .debit-sms');
    await firstSms.getByText("短信发送记录").waitFor();
    const checkOverview = async (members, net) => {
      assert.equal(await id("history-overview").locator("#consumption:visible").count(), 1);
      assert.equal(await id("history-members").innerText(), members);
      assert.equal(await id("history-net").innerText(), net);
      assert.equal(await id("history-cleared-members").innerText(), "0");
      for (const field of ["net", "gross", "refunds", "principal-debit", "gift-debit", "principal-remaining", "gift-remaining"]) {
        const value = id("history-" + field);
        assert(await value.isVisible());
        assert.match(await value.innerText(), /^¥[\d,]+\.\d{2}$/);
      }
      assert.equal(await id("history-net").innerText(), await id("history-principal-debit").innerText());
      assert.equal(await id("history-gift-debit").innerText(), "¥0.00");
      assert(await id("history-overview").evaluate(el => el.scrollWidth <= el.clientWidth + 1));
      assert(!(await id("consumption-scope").innerText()).includes("张会员卡"));
    };
    await checkOverview("1", "¥379.70");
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
    const orderKey = await id("receipt").locator(".receipt-banner").getAttribute("data-order-key");
    const picker = page.waitForEvent("filechooser");
    await uploadButton.click();
    await (await picker).setFiles({name:"slip.png", mimeType:"image/png",
      buffer:Buffer.from([137,80,78,71,13,10,26,10,12])});
    const posted = page.locator('article[data-receipt-id="2"]');
    await posted.waitFor();
    assert.equal(await posted.locator("a.receipt-preview").getAttribute("href"), "/card/api/receipts/" + orderKey + "/image");
    assert.deepEqual(writes, [...saleRequests, ...saleRequests]);
    await id("tab-sale").click();
    await id("receipt").locator(".receipt-preview").waitFor();
    assert.equal(await uploadButton.count(), 0);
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
    const capture = async name => {
      const dir = process.env.CARD_AUDIT_SHOTS;
      if (!dir) return;
      require("node:fs").mkdirSync(dir, {recursive: true});
      await page.screenshot({path: path.join(dir, width + "-" + name + ".png"), fullPage: true});
    };
    await id("overview-requests").waitFor();
    await capture("overview");
    await openLog();
    assert((await id("sms-log-scope").innerText()).includes("本店全部经手人"));
    await capture("sms-log");
    assert.equal(await logRows.getByText("cashier").count(),2);
    await id("tab-history").click();
    await firstSms.getByText("已送达").waitFor();
    assert.equal(await id("history-rows").locator(".debit-sms").count(),2);
    assert.equal(await firstSms.locator(".debit-sms-line").count(),1);
    assert(await id("history-summary").isVisible());
    assert(await id("history-overview").isVisible());
    assert(await id("consumption").isVisible());
    await checkOverview("2", "¥579.60");
    const reminder = id("history-missing");
    assert((await reminder.innerText()).includes("小票待补 1 笔"));
    assert(!(await reminder.innerText()).includes("无法继续收银"));
    await id("history-source").selectOption("gift");
    await reminder.filter({hasText:"小票待补 0 笔"}).waitFor();
    assert(await reminder.isDisabled());
    // Model a longer history, then use the real filtered result to check the shortcut.
    await page.route("**/api/history?source=principal", async route => {
      const response = await route.fetch();
      const data = await response.json();
      data.summary.count = 5;
      data.summary.pending_receipts = 3;
      await route.fulfill({response, json:data});
    }, {times:1});
    await id("history-source").selectOption("principal");
    await reminder.filter({hasText:"小票待补 3 笔。请及时补齐，超过 3 笔未补将无法继续收银。"}).waitFor();
    assert(await reminder.evaluate(node => node.classList.contains("urgent")));
    await reminder.click();
    await id("history-rows").locator("article").waitFor();
    assert.equal(await id("history-rows").locator("article").count(), 1);
    assert.equal(await id("history-pending-receipt").getAttribute("aria-pressed"), "true");
    assert.equal(await id("history-source").inputValue(), "principal");
    assert(await id("history-rows").evaluate(node => document.activeElement === node));
    assert(!(await reminder.innerText()).includes("无法继续收银"));
    await reminder.click();
    assert.equal(await id("history-pending-receipt").getAttribute("aria-pressed"), "true");
    await id("history-reset").click();
    await id("history-net").filter({hasText:"¥579.60"}).waitFor();
    if (width >= 1080) {
      await id("history-jump").click();
      assert(await id("history-rows").evaluate(node => document.activeElement === node));
      const orders = id("history-rows").locator("article");
      assert(await orders.evaluateAll(nodes => nodes.every(node => node.scrollWidth <= node.clientWidth + 1)));
      await checkReceiptLayout(page, width);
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
