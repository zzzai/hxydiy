const assert = require("node:assert/strict");
const { chromium } = require("playwright");
async function run(origin, width) {
  const browser = await chromium.launch({executablePath:process.env.CARD_TEST_BROWSER, headless:true});
  const errors = [];
  try {
    async function station(user) {
      const ctx = await browser.newContext({viewport:{width,height:850}});
      await ctx.route("**/*",r=>new URL(r.request().url()).origin === origin ? r.continue() : r.abort());
      const page = await ctx.newPage();
      page.setDefaultTimeout(9000);
      page.on("pageerror",error=>errors.push(error.message));
      const id = name => page.locator("#" + name);
      await page.goto(origin + "/card/");
      await id("username").fill(user);
      await id("password").fill("synthetic-credential");
      await id("password").press("Enter");
      return {page,id};
    }
    async function sale({page,id},number,amount) {
      await id("card-no").fill(number);
      await id("card-no").press("Enter");
      await id("start-sale").click();
      await id("custom-project").click();
      await id("custom-description").fill("测试消费");
      await id("custom-amount").fill(amount);
      await id("custom-amount").press("Enter");
      if (width<=760) await id("mobile-cart").click();
      assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    }
    async function evidence({id},bill) {
      await id("ticket-store").fill("测试店");
      await id("admin-evidence-ref").fill(bill);
      await id("admin-payment-label").fill("付款店");
      await id("admin-reason").fill("合成订单已核对");
    }
    async function submit({page,id}) {
      page.once("dialog",dialog=>dialog.accept());
      await id("admin-manual-submit").click();
    }
    const one=await station("cashier"), two=await station("relief");
    const {page,id}=one;
    await sale(one,"000010002","70");
    assert.equal(await page.getByText("更多操作",{exact:true}).count(),0);
    assert(await id("ticket-fields").isHidden());
    await id("admin-manual-open").click();
    assert(await id("admin-manual").locator("#ticket-fields").isVisible());
    await id("ticket-store").fill("测试店");
    await id("admin-evidence-ref").fill("A-11");
    await id("ticket-check").click();
    await id("ticket-status").getByText(/尚未登记/).waitFor();
    await id("admin-manual-close").click();
    assert(await id("ticket-fields").isHidden());
    await id("admin-manual-open").click();
    assert.equal(await id("admin-evidence-ref").inputValue(),"A-11");
    await evidence(one,"A-11");
    await id("admin-receipt-file").setInputFiles({name:"fake.png",mimeType:"image/png",buffer:Buffer.from("synthetic")});
    await id("admin-manual-close").click();
    page.once("dialog",dialog=>dialog.accept());
    await id("switch-card").click();
    await sale(one,"000010001","50");
    assert(await id("ticket-fields").isHidden());
    await id("admin-manual-open").click();
    for (const field of ["admin-evidence-ref","admin-payment-label","admin-reason","admin-receipt-file"])
      assert.equal(await id(field).inputValue(),"");
    await evidence(one,"B-22");
    await sale(two,"000010001","600");
    await two.id("admin-manual-open").click();
    await evidence(two,"C-33");
    await submit(two);
    await two.id("receipt").getByText("已扣款 ¥600.00").waitFor();
    await submit(one);
    await id("admin-manual-status").getByText(/余额已变动/).waitFor();
    await id("admin-manual-close").click();
    page.once("dialog",dialog=>dialog.accept());
    await id("switch-card").click();
    await sale(one,"000010001","50");
    assert(await id("admin-manual-open").isHidden());
    await id("gift-informed").check();
    await id("admin-manual-open").click();
    await evidence(one,"B-22");
    const slip = n => ({name:"slip.png",mimeType:"image/png",buffer:Buffer.from([137,80,78,71,13,10,26,10,n])});
    async function upload(station, button, n) {
      const picker=station.page.waitForEvent("filechooser");
      await button.click();
      await (await picker).setFiles(slip(n));
    }
    await id("admin-receipt-file").setInputFiles(slip(11));
    await id("retake-dialog").getByText(/票面文字模糊/).waitFor();
    assert.equal(await id("admin-room").inputValue(),"");
    assert.equal(await id("admin-evidence-ref").inputValue(),"B-22");
    assert(await id("scan-difference").isHidden());
    assert(await id("retake-dialog").evaluate(el=>el.scrollWidth<=el.clientWidth+1));
    assert.equal(await id("retake-now").innerText(),"重新上传小票");
    await upload(one,id("retake-now"),12);
    await id("retake-dialog").waitFor({state:"hidden"});
    assert.equal(await id("admin-reason").inputValue(),"合成订单已核对");
    await id("admin-scan-status").getByText(/照片已上传/).waitFor();
    let posts=0;
    await page.route("**/api/manual-debits",async route=>{
      posts++;
      await route.fetch();
      await route.abort();
    });
    await submit(one);
    await id("receipt").getByText("已扣款 ¥50.00").waitFor();
    assert((await id("receipt").innerText()).includes("本卡赠送金"));
    assert.equal(posts,1);
    assert.equal(await id("receipt").getByRole("button",{name:"上传小票",exact:true}).count(),0);
    assert.equal(await id("receipt").locator(".receipt-preview").count(),1);
    const admin=await station("admin");
    await admin.id("shift-report").getByText(/合计.*650.00/).waitFor();
    assert(await admin.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await admin.id("tab-history").click();
    const record=admin.page.locator('[data-receipt-id="2"]');
    await record.getByText("AI 已核对",{exact:true}).waitFor();
    assert.equal(await admin.id("history-members").innerText(),"1");
    assert.equal(await admin.id("history-cleared-members").innerText(),"1");
    assert.equal(await admin.id("history-principal-debit").innerText(),"¥600.00");
    assert.equal(await admin.id("history-gift-debit").innerText(),"¥50.00");
    const balance = await admin.id("history-principal-remaining").innerText();
    await admin.id("history-source").selectOption("gift");
    await admin.id("history-net").filter({hasText:"¥50.00"}).waitFor();
    assert.equal(await admin.id("history-cleared-members").innerText(),"0");
    assert.equal(await admin.id("history-principal-remaining").innerText(),balance);
    await admin.id("history-source").selectOption("");
    await admin.id("history-net").filter({hasText:"¥650.00"}).waitFor();
    assert.equal(await admin.id("history-cleared-members").innerText(),"1");
    assert.equal(await record.getByText("核对完成",{exact:true}).count(),0);
    await record.locator(".order-toggle").click();
    assert((await record.innerText()).includes("选钟 1 份"));
    assert((await record.innerText()).includes("测试茶水 · 2 件"));
    await admin.page.reload();
    await admin.id("tab-history").click();
    await record.getByText("AI 已核对",{exact:true}).waitFor();
    const earlier=admin.page.locator('[data-receipt-id="1"]');
    await earlier.locator(".order-toggle").click();
    await upload(admin,earlier.getByText("补传小票"),11);
    await admin.id("retake-dialog").getByText(/不会重复扣款/).waitFor();
    await admin.id("retake-later").click();
    await earlier.getByText(/票面文字模糊/).waitFor();
    await earlier.locator('.order-toggle[aria-expanded="false"]').click();
    await upload(admin,earlier.getByText("重新上传小票"),11);
    await admin.id("retake-dialog").getByText(/已保留原图/).waitFor();
    await admin.page.keyboard.press("Escape");
    await admin.id("retake-dialog").waitFor({state:"hidden"});
    await admin.id("history-unreviewed").click();
    await record.waitFor({state:"detached"});
    // The optional upload starts on the posted receipt, even if the scan response is slow.
    await sale(two,"000010002","70");
    let release, scanned;
    const delayed = new Promise(resolve => { release = resolve; });
    const started = new Promise(resolve => { scanned = resolve; });
    await two.page.route("**/api/receipts/scan", async route => {
      const response = await route.fetch();
      scanned();
      await delayed;
      await route.fulfill({response});
    }, {times:1});
    assert.equal(await two.page.getByRole("button",{name:"上传小票",exact:true}).count(),0);
    await two.id("admin-manual-open").click();
    assert(await two.id("admin-receipt-file").isVisible());
    await evidence(two,"A-11");
    await submit(two);
    await two.id("receipt").getByText("已扣款 ¥70.00").waitFor();
    await upload(two,two.id("receipt").getByRole("button",{name:"上传小票",exact:true}),13);
    await started;
    assert(await two.id("receipt").getByText("已扣款 ¥70.00").isVisible());
    release();
    await two.id("retake-dialog").getByText(/不会重复扣款/).waitFor();
    await two.id("retake-later").click();
    await two.page.locator('article[data-receipt-id="3"]').getByText(/票面文字模糊/).waitFor();
    assert.deepEqual(errors,[]);
    console.log(width+" PASS: split source race, staff handoff, lost response and daily close.");
  } finally { await browser.close(); }
}
run(process.argv[2],Number(process.argv[3])).catch(err=>{console.error(err);process.exitCode=1;});
