const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.MANAGER_TEST_PLAYWRIGHT || 'playwright');

const origin = process.env.MANAGER_RETURN_ORIGIN || 'http://127.0.0.1:19437';
assert.equal(new URL(origin).hostname, '127.0.0.1');
const out = process.env.MANAGER_RETURN_EVIDENCE_DIR || 'output/playwright/manager-returns';
const report = {environment:'Compiled manager UI → Chromium → loopback FastAPI → isolated SQLite; two synthetic stores', cases:[], http:[], screenshots:[], errors:[]};

async function main() {
  await fs.mkdir(out,{recursive:true});
  const browser = await chromium.launch({executablePath:process.env.MANAGER_CHROMIUM_EXECUTABLE, args:['--disable-background-networking']});
  const context = await browser.newContext({viewport:{width:390,height:844},isMobile:true,hasTouch:true,locale:'zh-CN',reducedMotion:'reduce',serviceWorkers:'block'});
  const page = await context.newPage();
  page.setDefaultTimeout(10000);
  const fixture = async (method, route) => {
    const response = await context.request[method](origin + '/fixture/returns/' + route);
    assert.equal(response.status(),200);
    return response.json();
  };
  const actors = {1:await fixture('get','session/1'),2:await fixture('get','session/2')};
  await context.addInitScript((actors) => {
    if (location.hostname !== '127.0.0.1') return;
    const session = actors[sessionStorage.getItem('return-fixture-actor') || '1'];
    localStorage.setItem('hxy_admin_token',session.token);
    localStorage.setItem('hxy_admin_staff',JSON.stringify(session.staff));
    localStorage.setItem('hxy_staff_auth_method','wecom');
  },actors);
  page.on('pageerror',e => report.errors.push(e.message));
  let dropFirst = true;
  let committed, release;
  const firstCommit = new Promise(resolve => { committed = resolve; });
  const allowDrop = new Promise(resolve => { release = resolve; });
  await context.route('**/*',async route => {
    const req = route.request(), url = new URL(req.url());
    if (url.origin !== origin) { report.errors.push('Unexpected origin'); return route.abort(); }
    if (!url.pathname.startsWith('/api/v1/')) return route.continue();
    const isReturn = url.pathname.endsWith('/returns');
    if (req.method() !== 'GET' && !isReturn) { report.errors.push('Unexpected write: ' + url.pathname); return route.abort(); }
    const response = await route.fetch();
    const body = req.postDataJSON();
    const store = Object.values(actors).find(value => req.headers().authorization === 'Bearer '+value.token)?.staff.store_id;
    if (isReturn) {
      const data = await response.json();
      report.http.push({method:req.method(),path:url.pathname,store,status:response.status(),
        ...(body ? {id:body.request_id,shipment:body.shipment_id,code:body.code,unit:body.unit,packs:body.packs,state:data.state} :
          {source_ready:data.source_ready,store_read:data.store_id})});
      if (dropFirst && req.method()==='POST') {
        dropFirst = false; committed(); await allowDrop; return route.abort('timedout');
      }
    }
    if (!response.ok()) report.errors.push(req.method()+' '+url.pathname+' '+response.status());
    return route.fulfill({response});
  });
  const button = (name,root=page) => root.getByRole('button',{name,exact:typeof name==='string'});
  const posts = () => report.http.filter(row => row.method==='POST');
  const ledger = () => fixture('get','ledger');
  const openOrder = async store => {
    await button('门店').click();
    await button('货架').click();
    await button('采购下单').click();
    await page.getByText('本店已订采购单',{exact:true}).click();
    await button(new RegExp(actors[store].order)).click();
    await page.getByText(actors[store].order,{exact:true}).waitFor();
    await page.getByText(/退货资料核对于/).waitFor();
  };
  const batch = (store, suffix='A') => page.locator('details.agenda-detail').filter({has:page.locator('summary').filter({hasText:'RET-'+store+'-'+suffix+' ·'})});
  const openBatch = async (store,suffix='A') => {
    const target=batch(store,suffix);
    await target.locator(':scope > summary').click();
    const panel=target.getByRole('region',{name:'本批退货交接'});
    await panel.waitFor();
    return panel;
  };
  const figure = (panel,label) => panel.locator('dl > div').filter({has:page.getByText(label,{exact:true})}).locator('dd').innerText();
  const check = async (panel,label,value) => { await panel.locator('dl > div').filter({has:page.getByText(label,{exact:true})}).getByText(value,{exact:true}).waitFor(); };
  const snap = async (name,element) => {
    await element.evaluate(node => node.scrollIntoView({block:'center'}));
    await page.screenshot({path:path.join(out,name+'.png'),animations:'disabled'});
    report.screenshots.push(name+'.png');
  };
  try {
    await page.goto(origin+'/technician/store');
    await openOrder(1);
    const first = await openBatch(1);
    await check(first,'仓库已收回','2 包');
    assert.equal(await figure(first,'本店已交出'),'0 包');
    await first.getByText('仓库已有收回记录，以前交出的货无需补登。').waitFor();
    await first.getByText(/交接记录与仓库单据/).click();
    await first.getByText(/TH-BASE-01/).waitFor();
    await page.getByText(/待核对的仓库单据/).click();
    await page.getByText('TH-CHECK-01',{exact:true}).waitFor();
    assert.deepEqual(await ledger(),[]);
    assert.equal(posts().length,0);
    await snap('01-original-warehouse',first);
    report.cases.push('Original warehouse document and unmatched document visible on owned order; opening and closing have no writes');

    await first.getByLabel('本批商品').selectOption({label:'护理油 · S2（箱）'});
    assert.equal(await figure(first,'本批已入库'),'3 箱');
    await first.getByLabel('本批商品').selectOption({label:'茶饮杯 · S1（包）'});
    await button('登记本次交出',first).click();
    const amount=first.getByLabel('本次交出数量（包）');
    const confirm=button('货已交出，确认登记',first);
    for (const value of ['0','-1','3.0001','0.00001']) { await amount.fill(value); assert.equal(await confirm.isDisabled(),true); }
    await amount.fill('0.5001');
    await button('取消',first).click();
    assert.equal(posts().length,0);
    await button('登记本次交出',first).click();
    await amount.fill('0.5001');
    const readBefore=report.http.length;
    await Promise.all([page.waitForResponse(r=>r.url().endsWith('/returns') && r.request().method()==='GET'),
      page.evaluate(() => window.dispatchEvent(new Event('focus')))]);
    await confirm.waitFor({state:'visible'});
    assert.equal(await amount.inputValue(),'0.5001');
    assert.ok(report.http.length>readBefore);
    for (const width of [320,390,768]) {
      await page.setViewportSize({width,height:844});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth>innerWidth),false);
    }
    await page.setViewportSize({width:390,height:844});
    await snap('02-handoff-confirm',first);
    assert.equal(posts().length,0);
    await confirm.scrollIntoViewIfNeeded();
    const box=await confirm.boundingBox();
    const point=[box.x+box.width/2,box.y+box.height/2];
    await page.touchscreen.tap(...point);
    await firstCommit;
    await page.touchscreen.tap(...point);
    assert.equal(posts().length,1);
    release();
    await first.getByText(/交接回执待核对/).waitFor();
    await snap('03-uncertain-receipt',first);
    let rows=await ledger();
    assert.equal(rows.filter(row=>row.kind==='handoff').length,1);
    assert.deepEqual(rows.filter(row=>row.kind==='handoff').map(row=>[row.store,row.sku,row.packs,row.stock]),[[1,'S1','0.5001','5.0010']]);
    report.cases.push('Real touches, zero/over-limit/precision checks, cancel, focus refresh, 320/390/768 widths, double tap creates one physical handoff');

    await page.evaluate(()=>sessionStorage.setItem('return-fixture-actor','2'));
    await page.reload();
    await openOrder(2);
    const second=await openBatch(2);
    assert.equal(await figure(second,'本店已交出'),'0 包');
    assert.equal(await figure(second,'仓库已收回'),'0 包');
    assert.equal(await button('用原请求核对交接回执',second).count(),0);
    assert.equal(await page.getByText(/TH-CHECK-01/).count(),0);
    await snap('04-other-store',second);
    assert.equal(posts().length,1);
    await page.evaluate(()=>sessionStorage.setItem('return-fixture-actor','1'));
    await page.reload();
    await openOrder(1);
    const restored=await openBatch(1);
    await button('用原请求核对交接回执',restored).click();
    await restored.getByText('已登记本店交出 0.5001 包').waitFor();
    await check(restored,'本店已交出','0.5001 包');
    assert.deepEqual(posts().map(r=>r.state),['recorded','already_recorded']);
    assert.equal(posts()[0].id,posts()[1].id);
    assert.equal(posts()[0].packs,posts()[1].packs);
    rows=await ledger();
    assert.equal(rows.filter(row=>row.kind==='handoff').length,1);
    report.cases.push('Lost committed response, page reload, second store isolation, same immutable request and amount after reopening; one database row');

    await button('登记本次交出',restored).click();
    await restored.getByLabel('本次交出数量（包）').fill('1');
    await button('货已交出，确认登记',restored).click();
    await check(restored,'退货在途','1.5001 包');
    assert.notEqual(posts()[2].id,posts()[0].id);
    await fixture('post','source/warehouse');
    await button('刷新退货进度').click();
    await check(restored,'退货在途','0.5001 包');
    await check(restored,'仓库已收回','3 包');
    await restored.getByText(/交接记录与仓库单据/).click();
    await restored.getByText(/TH-AFTER-01/).waitFor();
    await snap('05-partial-warehouse',restored);
    const covered=await openBatch(1,'B');
    await check(covered,'本批已入库','1 包');
    assert.equal(await button('登记本次交出',covered).isEnabled(),true);
    await fixture('post','source/stale');
    await button('刷新退货进度').click();
    await page.getByText(/暂停登记新交接。上次核对时间/).waitFor();
    assert.equal(await button('登记本次交出',restored).isDisabled(),true);
    assert.equal(await button('登记本次交出',covered).isDisabled(),true);
    await check(restored,'本店已交出','1.5001 包');
    await snap('06-stale-history',page.getByText(/暂停登记新交接。上次核对时间/));
    await fixture('post','source/ready');
    await button('刷新退货进度').click();
    await page.getByText(/退货资料核对于/).waitFor();
    assert.equal(posts().length,3);
    report.cases.push('Separate second partial handoff, warehouse-only progress refresh, included-in-count eligibility, stale source blocks handoffs and retains history');

    await button('本店库存').click();
    await button(/茶饮杯/).click();
    let dialog=page.getByRole('dialog');
    await dialog.getByText('盘后实际退货').waitFor();
    await dialog.getByText('35.001 只',{exact:true}).waitFor();
    await snap('07-inventory',dialog);
    await dialog.locator('.ant-modal-close').click();
    await page.getByLabel('库存状态').selectOption('check');
    await button(/护理油.*退货需核对/).click();
    dialog=page.getByRole('dialog');
    await dialog.getByText('退货需核对',{exact:true}).waitFor();
    assert.equal(await dialog.getByText('建议采购',{exact:true}).count(),0);
    await dialog.locator('.ant-modal-close').click();
    await button('供货单').click();
    const historical=page.locator('.stock-order').filter({hasText:'HXY20991203-8001'});
    await Promise.all([page.waitForResponse(r=>r.url().includes('/orders/HXY20991203-8001')),historical.locator('summary').click()]);
    assert.equal(await button('查看采购与到货批次',historical).count(),0);
    await button('采购下单').click();
    await page.getByText('本店已订采购单',{exact:true}).click();
    assert.equal(await button(/HXY20991104-1000/).count(),0);
    await page.getByLabel('查更早的供货单').fill('hxy20991104-1000');
    await button('按单号查询').click();
    await page.getByText('HXY20991104-1000',{exact:true}).waitFor();
    assert.equal(await button('登记本次交出').count(),0);
    rows=await ledger();
    assert.equal(rows.filter(row=>row.kind==='handoff').length,2);
    assert.equal(rows.filter(row=>row.store===2).length,0);
    assert.ok(report.http.filter(row=>row.method==='GET').every(row=>row.store_read===row.store));
    assert.deepEqual(report.errors,[]);
    report.cases.push('Physical stock debited once, blocked SKU offers no refill estimate, historical non-DIY document is view-only, older owned orders recover by full order number');
    report.ledger=rows;
    report.passed=true;
  } catch (error) {
    report.failure=String(error.stack || error); report.passed=false;
    await page.screenshot({path:path.join(out,'failure.png')}).catch(()=>{});
    throw error;
  } finally {
    release();
    await fs.writeFile(path.join(out,'manager-return-browser.json'),JSON.stringify(report,null,2)+'\n');
    await browser.close();
  }
}
main().catch(error=>{console.error(error.message);process.exitCode=1;});
