const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const path = require('node:path');
const { chromium } = require(process.env.MANAGER_TEST_PLAYWRIGHT || 'playwright');
const origin = process.env.MANAGER_AGENDA_ORIGIN || 'http://127.0.0.1:18431';
const api = process.env.MANAGER_STOCK_API || 'http://127.0.0.1:18436';
if ([api,origin].some(value => new URL(value).hostname !== '127.0.0.1')) throw new Error('Loopback only');
const out = process.env.MANAGER_AGENDA_EVIDENCE_DIR || 'output/playwright/manager-stock';
const report = {environment:'Chromium → loopback FastAPI → fresh SQLite; synthetic store catalog and supplier quote', cases:[], http:[], errors:[], screenshots:[]};

async function main() {
  await fs.mkdir(out,{recursive:true});
  const browser = await chromium.launch({executablePath:process.env.MANAGER_CHROMIUM_EXECUTABLE, args:['--disable-background-networking']});
  const ctx = await browser.newContext({viewport:{width:390,height:844}, reducedMotion:'reduce', serviceWorkers:'block'});
  const page = await ctx.newPage();
  page.setDefaultTimeout(12000);
  try {
    const session = await (await ctx.request.get(api + '/fixture/session')).json();
    const {day,yesterday} = session;
    let drop = true, dropReceipt = true, dropOpening = true;
    await ctx.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || url.pathname.startsWith('/api/')) { report.errors.push('unexpected origin or API'); return route.abort(); }
      if (!url.pathname.startsWith('/__stock_fixture/admin/v2/manager/supply/')) return route.continue();
      const endpoint = url.pathname.slice('/__stock_fixture'.length);
      const request = route.request();
      const response = await ctx.request.fetch(api + endpoint + url.search, {method:request.method(), headers:{Authorization:'Bearer ' + session.token, 'Content-Type':'application/json'}, data:request.postData() || undefined});
      const body = request.postDataJSON();
      report.http.push({method:request.method(), endpoint, status:response.status(), ...(body?.request_id ? {id:body.request_id, kind:body.kind} : {})});
      if (!response.ok()) report.errors.push(endpoint + ' ' + response.status());
      if (dropOpening && body?.kind === 'count' && body?.sku === 'S2' && response.ok()) {
        dropOpening = false;
        return route.abort('connectionreset');
      }
      if (drop && body?.kind === 'issue' && response.ok()) { drop = false; return route.abort('connectionreset'); }
      if (dropReceipt && endpoint.endsWith('/receipts') && body?.lines?.[0]?.quantity === '2' && response.ok()) {
        dropReceipt = false;
        return route.abort('connectionreset');
      }
      return route.fulfill({response});
    });
    const button = (name,root=page) => root.getByRole('button',{name,exact:typeof name === 'string'});
    const modal = () => page.getByRole('dialog').last();
    const close = () => modal().locator('.ant-modal-close').click();
    async function shot(name) {
      await page.screenshot({path:path.join(out,name+'.png'),animations:'disabled',style:'[data-fixture-controls]{display:none!important}'});
      report.screenshots.push(name+'.png');
    }
    await page.goto(origin+'/technician/store?section=shelf&scenario=shelf-http&reset=1');
    await page.addStyleTag({content:'[data-fixture-controls]{display:none!important}'});
    await button('本店库存').waitFor();
    await button(/茶饮杯/).waitFor();
    for (const width of [320,390,768]) {
      await page.setViewportSize({width,height:844});
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth > innerWidth),false);
    }
    await page.setViewportSize({width:390,height:844});
    await page.getByLabel('存放区域').selectOption('备品间');
    assert.equal(await page.locator('.stock-tile').count(),1);
    await page.getByLabel('存放区域').selectOption('');
    await page.getByLabel('供货品类').selectOption('销售品');
    assert.equal(await page.locator('.stock-tile').count(),1);
    await page.getByLabel('供货品类').selectOption('');
    report.cases.push('message link, store filters and 320/390/768px geometry');

    assert.equal(await button(/全店客量日结/).count(), 0);
    for (const [revision, guests] of [[0,12],[1,13]]) {
      const result = await ctx.request.post(api + '/admin/v2/manager/supply/inventory/traffic', {
        headers:{Authorization:'Bearer ' + session.token},
        data:{store_id:1, request_id:require('node:crypto').randomUUID(), day:yesterday, guests,
          previous_revision:revision, evidence:'Synthetic business-day source'},
      });
      assert.ok(result.ok());
    }
    await page.goto(origin+'/technician/store?section=shelf&scenario=shelf-http&reset=1');
    await page.addStyleTag({content:'[data-fixture-controls]{display:none!important}'});
    await page.getByText('建议补 6 包').waitFor();
    await page.waitForFunction(() => document.querySelector('.stock-thumbnail img')?.naturalWidth > 0);
    await shot('stock-shelf-390');
    await page.locator('.stock-grid').scrollIntoViewIfNeeded();
    assert.ok(await page.locator('.stock-thumbnail img').evaluate(img => img.getBoundingClientRect().bottom <= img.parentElement.getBoundingClientRect().bottom + 1));
    await shot('stock-product-cards-390');
    report.cases.push('close and correct exact prior business day; compute shortage after in-transit and ordered packs');

    await button('去补货').click();
    await button(/加入缺货商品/).click();
    assert.equal(await page.getByLabel('茶饮杯采购数量').inputValue(),'6');
    await button('预览本店价格').click();
    await page.locator('.purchase-quote').waitFor();
    assert.match(await page.locator('.purchase-quote').innerText(),/74\.07/);
    await shot('stock-branch-quote-390');
    report.cases.push('shortage suggestions to editable cart and current store quote over HTTP');

    await button(/确认下单/).click();
    const arrived = page.locator('.manager-purchase details').filter({hasText:'TEST-BATCH-1'});
    await arrived.locator('summary').click();
    await arrived.getByLabel('茶饮杯本批实际收到的数量').fill('1');
    await button('确认本批实收并入库',arrived).click();
    await arrived.getByText(/实点与实发有差异/).waitFor();
    let events = await (await ctx.request.get(api+'/fixture/observations')).json();
    assert.equal(events.events.filter(e=>e.kind==='receipt').length,0);
    await arrived.getByLabel('茶饮杯本批实际收到的数量').fill('2');
    await button('确认本批实收并入库',arrived).click();
    await button('用原请求核对入库回执',arrived).click();
    await arrived.getByText(/本批实收已经入库/).waitFor();
    await shot('stock-batch-receipt-390');
    await button('查看供货单详情').click();
    const linked = page.locator('.stock-order').filter({hasText:'HXY20991204-9001'});
    await button('查看采购与到货批次',linked).click();
    await page.locator('.manager-purchase summary').filter({hasText:'TEST-BATCH-1'}).waitFor();
    await button('新建采购车').click();
    await button('供货单').click();
    await button('查看采购与到货批次',linked).click();
    await page.locator('.manager-purchase summary').filter({hasText:'TEST-BATCH-2'}).waitFor();
    await button('本店库存').click();
    await page.getByText('估余 47 只').waitFor();
    events = await (await ctx.request.get(api+'/fixture/observations')).json();
    assert.deepEqual(events.events.filter(e=>e.kind==='receipt').map(e=>e.quantity),[20]);
    const receipts=report.http.filter(r=>r.endpoint.endsWith('/receipts'));
    assert.equal(receipts.length,3);
    assert.equal(receipts[1].id,receipts[2].id);
    report.cases.push('signed batch only: mismatch records zero stock; received two packages only; lost receipt retries same request and refreshes branch stock exactly once');

    await button('供货单').click();
    for (const [group,id] of [['待发货','HXY20991203-8003'],['在途','HXY20991203-8002'],['历史','HXY20991203-8001']]) {
      await button(group).click(); assert.equal(await page.locator('.stock-order').count(),group === '在途' ? 2 : 1);
      await page.locator('.stock-order summary').filter({hasText:id}).click();
    }
    assert.equal(await button(/登记实收|查看采购与到货批次/).count(),0);
    await shot('stock-orders-390');
    report.cases.push('open, in-transit and historical source statuses; no historic receipt action');

    await button('本店库存').click();
    await button('继续盘点').click();
    const lookup = page.getByLabel('查找待盘货品');
    await lookup.fill('S2');
    assert.equal(await page.locator('.stock-tile').count(),1);
    await button(/护理油/).click();
    assert.equal(await modal().getByLabel('盘点单位',{exact:true}).inputValue(),'箱');
    await modal().getByLabel('盘点单位',{exact:true}).fill('瓶');
    await modal().getByLabel('营业日').fill(yesterday);
    const amount = modal().getByLabel('闭店实盘数量（瓶）');
    assert.equal(await amount.inputValue(),'');
    await button('保存闭店实盘',modal()).click();
    assert.equal(await amount.evaluate(el => el.validity.valueMissing),true);
    await amount.fill('0');
    await shot('stock-first-count-390');
    await button('保存闭店实盘',modal()).click();
    await button('重试原记录').click();
    await page.getByText('本店目录内的货品都已实盘。').waitFor();
    await button('查看全部').click();
    await button(/护理油.*实盘 0 瓶/).click();
    await modal().getByText('实盘 0 瓶',{exact:true}).waitFor();
    assert.equal(await modal().getByText('建议采购',{exact:true}).count(),0);
    await shot('stock-confirmed-count-390');
    const openingPosts=report.http.filter(r=>r.kind==='count');
    assert.equal(openingPosts.length,2);
    assert.equal(openingPosts[0].id,openingPosts[1].id);
    report.cases.push('search uncounted SKU; explicit physical unit and real zero before rules; blank prevented; retry once after lost confirmation; no invented estimate or suggestion');
    await button('库存规则',modal()).click();
    await modal().getByLabel('存放区域').fill('前台');
    const ruleUnit = modal().getByLabel('盘点单位',{exact:true});
    assert.equal(await ruleUnit.inputValue(),'瓶');
    assert.equal(await ruleUnit.evaluate(el => el.readOnly),true);
    await modal().getByLabel('每箱含多少盘点单位').fill('6');
    assert.equal(await modal().getByRole('option',{name:'按全店客量估用'}).count(),0);
    await modal().getByLabel('预警线').fill('3');
    await modal().getByLabel('补至数量').fill('12');
    await button('保存库存规则',modal()).click();
    await button('闭店实盘',modal()).click();
    await modal().getByLabel('营业日').fill(yesterday);
    await modal().getByLabel('闭店实盘数量（瓶）').fill('12');
    await button('保存闭店实盘',modal()).click();
    await button('登记领用',modal()).click();
    await modal().getByLabel('实际数量（瓶）').fill('2');
    await modal().getByLabel('登记原因').fill('柜台实际领用');
    await button('保存登记领用',modal()).click();
    await button('重试原记录').waitFor();
    await page.goto(origin+'/technician/store?section=shelf&scenario=shelf-http&reset=1');
    await button('重试原记录').click();
    await page.getByText('估余 10 瓶').waitFor();
    await button(/护理油/).click(); await button('登记报损',modal()).click();
    await modal().getByLabel('实际数量（瓶）').fill('1');
    await modal().getByLabel('登记原因').fill('破损一瓶');
    await button('保存登记报损',modal()).click();
    await modal().getByText('9 瓶',{exact:true}).waitFor();
    await close();
    const observed = await (await ctx.request.get(api+'/fixture/observations')).json();
    assert.deepEqual(observed.traffic,[12,13]);
    assert.deepEqual(observed.events.filter(e=>e.sku==='S2').map(e=>[e.kind,e.quantity]),[['count',0],['count',12],['issue',2],['loss',1]]);
    const issues=report.http.filter(r=>r.kind==='issue');
    assert.equal(issues.length,2);
    assert.equal(issues[0].id,issues[1].id);
    assert.equal(day >= yesterday,true);
    report.cases.push('new manual SKU rule, opening count, issued quantity with lost HTTP response and scoped retry after reload, loss and physical event counts');
    assert.deepEqual(report.errors,[]);
    report.passed=true;
  } catch(e) { report.failure=e.message; report.passed=false; await page.screenshot({path:path.join(out,'stock-failure.png')}).catch(()=>{}); throw e; }
  finally { await fs.writeFile(path.join(out,'stock-browser-receipt.json'),JSON.stringify(report,null,2)+'\n'); await browser.close(); }
}
main().catch(e=>{console.error(e.message);process.exitCode=1;});
