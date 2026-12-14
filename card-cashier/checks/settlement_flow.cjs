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
    await id("admin-manual-open").click();
    await evidence(one,"A-11");
    await id("admin-receipt-file").setInputFiles({name:"fake.png",mimeType:"image/png",buffer:Buffer.from("synthetic")});
    await id("admin-manual-close").click();
    page.once("dialog",dialog=>dialog.accept());
    await id("switch-card").click();
    await sale(one,"000010001","50");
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
    await id("admin-receipt-file").setInputFiles({name:"slip.png",mimeType:"image/png",buffer:Buffer.from([137,80,78,71,13,10,26,10,12])});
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
    const admin=await station("admin");
    await admin.id("shift-report").getByText(/合计.*650.00/).waitFor();
    assert(await admin.page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1));
    await admin.id("tab-history").click();
    const record=admin.page.locator('[data-receipt-id="2"]');
    await record.getByText("AI 已核对",{exact:true}).waitFor();
    assert.equal(await record.getByText("核对完成",{exact:true}).count(),0);
    assert((await record.innerText()).includes("选钟 1 份"));
    assert((await record.innerText()).includes("测试茶水 · 2 件"));
    await admin.page.reload();
    await admin.id("tab-history").click();
    await record.getByText("AI 已核对",{exact:true}).waitFor();
    await admin.id("history-unreviewed").click();
    await record.waitFor({state:"detached"});
    assert.deepEqual(errors,[]);
    console.log(width+" PASS: split source race, staff handoff, lost response and daily close.");
  } finally { await browser.close(); }
}
run(process.argv[2],Number(process.argv[3])).catch(err=>{console.error(err);process.exitCode=1;});
