const fs = require('node:fs/promises');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require(process.env.MANAGER_TEST_PLAYWRIGHT || 'playwright');

const head = process.env.MANAGER_TEST_HEAD;
const origin = 'http://127.0.0.1:18420';
const out = path.join('output/playwright/manager-mobile', head);
if (!/^[a-f0-9]{40}$/.test(head) || head !== process.env.MANAGER_TEST_HEAD) throw new Error('Exact PR head is required');

const report = { head, productionWrites: 0, passed: false, cases: [], screenshots: [], unexpectedRequests: [], pageErrors: [] };
let browserInstance, context, page, phase = 'startup';

async function check(name, fn) {
  phase = name;
  try { await fn(); report.cases.push({ name, passed: true }); }
  catch (failure) {
    report.cases.push({ name, passed: false, failure: failure.message.slice(0, 700) });
    if (page && !page.isClosed()) await shot('failure-' + report.cases.length).catch(() => undefined);
  }
}
async function shot(name) {
  const file = name + '.png';
  await page.screenshot({ path: path.join(out, file), fullPage: false, animations: 'disabled',
    style: '[data-fixture-controls], .ant-message { display: none !important; }' });
  report.screenshots.push(file);
}
async function start(scenario = 'normal', width = 375, route = '/technician/store') {
  await page.setViewportSize({ width, height: 812 });
  const entry = new URL(route, origin);
  entry.searchParams.set('scenario', scenario);
  entry.searchParams.set('reset', '1');
  await page.goto(entry.href, { waitUntil: 'domcontentloaded' });
  await page.locator('aside').waitFor();
}
async function loaded() { await page.locator('.manager-p0-page').waitFor(); }
async function tab(label) { await page.locator('.manager-p0-nav button').filter({ hasText: label }).click(); }
async function inspection() {
  await tab('门店'); await page.getByRole('button', {name:'区域巡检',exact:true}).click();
  await page.getByRole('button', { name: '全部区域巡检', exact: true }).click();
}
async function positions() {
  await tab('门店'); await page.getByRole('button', { name: '门店事务', exact: true }).click();
  await page.getByRole('button', { name: /选单与服务位/ }).click();
}
async function noOverflow() {
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true, 'Page must not overflow horizontally');
  for (const button of await page.locator('.manager-p0-nav button').all()) {
    const box = await button.boundingBox();
    assert.ok(box && box.height >= 44, 'Bottom nav must be touch-sized');
  }
}
async function slots() {
  return page.evaluate(() => ({
    manager: Boolean(localStorage.getItem('hxy_admin_token')),
    technician: Boolean(localStorage.getItem('hxy_technician_token')),
    trustedDeparture: sessionStorage.getItem('synthetic-pagehide') === 'true',
  }));
}
async function fixtureControl(name) {
  await page.locator('aside').getByRole('button', { name, exact: true }).evaluate((button) => button.click());
}

async function main() {
  await fs.mkdir(out, { recursive: true });
  try {
    browserInstance = await chromium.launch({ headless: true, channel: 'chromium', executablePath: process.env.MANAGER_CHROMIUM_EXECUTABLE, args: ['--disable-background-networking', '--use-fake-device-for-media-stream'] });
    context = await browserInstance.newContext({ viewport: { width: 375, height: 812 }, serviceWorkers: 'block', timezoneId: 'Asia/Shanghai' });
    context.setDefaultTimeout(15000);
    await context.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== origin || url.pathname.startsWith('/api/')) {
        report.unexpectedRequests.push({ origin: url.origin, path: url.pathname });
        await route.abort('blockedbyclient');
        return;
      }
      await route.continue();
    });
    await context.addInitScript(() => {
      if (location.origin !== 'http://127.0.0.1:18420') return;
      window.addEventListener('pagehide', (event) => sessionStorage.setItem('synthetic-pagehide', String(event.isTrusted)));
    });
    page = await context.newPage();
    page.on('pageerror', (error) => report.pageErrors.push(error.message.slice(0, 300)));

    for (const width of [320, 360, 390, 430, 768]) await check('layout-' + width, async () => {
      await start('normal', width); await loaded();
      assert.equal(await page.locator('.manager-p0-page').count(), 1);
      assert.equal(await page.locator('.manager-p0-nav button').count(), 4);
      assert.match(await page.locator('.manager-p0-page').innerText(), /今日|现场|券|我的/);
      await noOverflow(); await shot('today-' + width);
      await inspection(); await page.locator('.manager-p0-area').first().waitFor();
      assert.equal(await page.locator('.manager-p0-area').count(), 6);
      await noOverflow(); await shot('ops-' + width);
    });

    await check('historical-original-available-without-todays-report', async () => {
      await start('history-without-today', 320); await loaded();
      await inspection();
      const link = page.getByRole('button', { name: '历史巡检', exact: true });
      const box = await link.boundingBox();
      assert.ok(box && box.y >= 0 && box.y + box.height <= 740 && box.height >= 44);
      await page.getByText('今日巡检暂时不可用').waitFor();
      await link.click();
      const history = page.getByRole('region', { name: '历史巡检照片' });
      const day = history.getByLabel('巡检日期');
      const value = await day.inputValue();
      assert.match(value, /^\d{4}-\d{2}-\d{2}$/);
      await history.getByRole('img', { name: '打水房照片 1' }).click();
      await page.locator('.ant-image-preview-img').waitFor();
      await page.keyboard.press('Escape');
      await history.getByRole('button', { name: '前一天' }).click();
      assert.notEqual(await day.inputValue(), value);
      await history.getByRole('button', { name: '后一天' }).click();
      assert.equal(await day.inputValue(), value);
      assert.equal(await history.getByRole('button', { name: /拍照|更换|送审/ }).count(), 0);
      await noOverflow(); await shot('inspection-history-320');
    });

    await check('independent-room-both-entries-return-to-origin', async () => {
      await start('recording'); await loaded();
      await page.getByRole('button', {name:/每日会议录音/}).click();
      await page.waitForURL('**/store/recordings');
      await page.getByRole('heading', {name:'每日会议录音'}).waitFor();
      assert.equal(await page.locator('.manager-p0-nav').count(), 0);
      await page.getByRole('button', {name:'返回',exact:true}).click();
      await page.getByRole('heading', {name:'今日',exact:true}).waitFor();
      await page.getByRole('button',{name:/会议纪要/}).click();
      await page.getByRole('heading', {name:'每日会议录音'}).waitFor();
      await page.getByRole('button', {name:'返回',exact:true}).click();
      await tab('门店');
      assert.equal(await page.getByText(/会议纪要|打开录音室|当班交接/).count(),0);
    });

    await check('agenda-scope-ordered-work-and-read-only-goods', async () => {
      await start('agenda'); await loaded();
      const first = page.getByRole('region', {name:'先办事项'});
      await first.getByRole('heading', {name:'约定顾客1'}).waitFor();
      assert.deepEqual(await page.locator('.manager-p0-nav button').allTextContents(), ['今日','会员与券','技师','门店']);
      assert.equal(await page.locator('.daily-work button').count(),3);
      assert.equal(await page.getByText('当班交接').count(),0);
      await page.getByRole('button',{name:/会议纪要/}).click();
      await page.getByText(/核对当班用品/).waitFor();
      await page.getByRole('button',{name:'返回',exact:true}).click();
      await page.getByRole('button', {name:/全部事项/}).click();
      const agendaDialog = page.getByRole('dialog', {name:'今日事项'});
      await agendaDialog.getByRole('button', {name:/^货 /}).click();
      assert.equal(await agendaDialog.getByText('约定顾客1').count(), 0);
      await agendaDialog.getByRole('button', {name:/测试供货单/}).click();
      await page.getByText(/下单 2 盒，已发 2 盒/).waitFor();
      await page.getByText('测试耗材', {exact:true}).first().waitFor();
      await tab('会员与券');
      await page.getByRole('button', {name:'搜索会员'}).click();
      await page.getByLabel('查本店会员').fill('1234'); await page.getByRole('button', {name:'查询',exact:true}).click();
      await page.getByRole('button', {name:/合成会员.*1234/}).click();
      await page.getByText('原有会员权益有效').waitFor();
      await fixtureControl('换店长（合成）'); await loaded();
      await first.getByRole('heading', {name:'约定顾客2'}).waitFor();
      assert.equal(await page.getByText('合成会员', {exact:true}).count(),0);
    });

    await check('agenda-late-read-after-store-switch', async () => {
      await start('agenda-race'); await loaded();
      await fixtureControl('换店长（合成）');
      await page.getByRole('heading', {name:'约定顾客2'}).waitFor();
      await page.waitForTimeout(2300);
      assert.equal(await page.getByText('约定顾客1', {exact:true}).count(),0);
      await noOverflow();
    });

    await check('inspection-live-camera-only-and-retake', async () => {
      await start('inspection-photos'); await loaded();
      await inspection();
      const area = page.locator('.manager-p0-area[aria-label="煮药区"]');
      const camera = area.getByRole('button', { name: '现场拍照' });
      assert.equal(await page.getByText('从相册选').count(), 0);
      assert.equal(await page.locator('.manager-p0-area-grid input[type=file]').count(), 0);
      await context.grantPermissions([], { origin });
      await camera.click();
      await page.getByRole('alert').filter({ hasText: /允许访问相机/ }).waitFor();
      assert.equal(await page.getByRole('button', { name: '拍摄并保存' }).count(), 0);
      await context.grantPermissions(['camera'], { origin });
      await page.getByRole('button', { name: '重试相机' }).click();
      const shoot = async () => {
        await page.getByRole('button', { name: '拍摄并保存' }).click();
        await page.getByRole('dialog').waitFor({ state: 'hidden' });
      };
      await shoot();
      await area.getByText('1 张', { exact: true }).waitFor();
      for (let count = 2; count <= 3; count++) {
        await camera.click(); await shoot();
        await area.getByText(count + ' 张', { exact: true }).waitFor();
      }
      assert.equal(await camera.count(), 0);
      await area.getByRole('button', { name: '煮药区照片与审核' }).click();
      const album = page.getByRole('region', { name: '煮药区已拍照片' });
      await album.getByRole('img', { name: '煮药区照片 3' }).waitFor();
      assert.equal(await album.getByRole('img', { name: /煮药区照片/ }).count(), 3);
      page.once('dialog', dialog => dialog.accept());
      await album.getByRole('button', { name: '更换煮药区第 2 张' }).click();
      await shoot();
      await album.getByRole('button', { name: '更换煮药区第 2 张' }).waitFor();
      await page.waitForFunction(() => !document.querySelector('.manager-p0-area[aria-label="煮药区"] button')?.disabled);
      assert.equal(await page.getByRole('progressbar', { name: '已完成拍摄点' }).getAttribute('value'), '4');
      await noOverflow();
    });

    await check('huafu-four-independent-spa-rooms', async () => {
      await start('huafu-inspection'); await loaded();
      await inspection();
      const rooms = page.getByRole('region', { name: 'SPA 房', exact: true });
      await rooms.waitFor();
      assert.equal(await page.locator('.manager-p0-area').count(), 12);
      assert.deepEqual(await rooms.locator('.inspection-point strong').allTextContents(), ['半夏', '忍冬', '杜若', '青黛']);
      await shot('huafu-inspection-overview');
      const filters = page.getByRole('group', { name: '筛选拍摄点' });
      await filters.getByRole('button', { name: /待拍/ }).click();
      assert.equal(await page.locator('.inspection-point').count(), 9);
      await filters.getByRole('button', { name: /已拍/ }).click();
      assert.equal(await page.locator('.inspection-point').count(), 3);
      await filters.getByRole('button', { name: /全部/ }).click();
      await context.grantPermissions(['camera'], { origin });
      await rooms.locator('[aria-label="杜若"]').getByRole('button', { name: '现场拍照' }).click();
      await page.getByRole('dialog', { name: 'SPA 房·杜若 · 现场拍照' }).getByRole('button', { name: '拍摄并保存' }).click();
      await rooms.getByText('已拍 1/4 间').waitFor();
      await rooms.locator('[aria-label="青黛"]').getByText('待拍', { exact: true }).waitFor();
      await rooms.locator('[aria-label="杜若"]').getByText('1 张', { exact: true }).waitFor();
      await filters.getByRole('button', { name: /已拍/ }).click();
      await rooms.getByRole('button', { name: '杜若照片与审核' }).click();
      await rooms.getByRole('region', { name: '杜若已拍照片' }).waitFor();
      await rooms.getByRole('button', { name: '收起杜若照片' }).click();
      await filters.getByRole('button', { name: /待拍/ }).click();
      assert.equal(await page.locator('.inspection-point').count(), 8);
      await filters.getByRole('button', { name: /全部/ }).click();
      await page.setViewportSize({ width: 320, height: 740 }); await noOverflow();
      for (const btn of await rooms.locator('.inspection-point button').all()) {
        const box = await btn.boundingBox(); assert.ok(box && box.width >= 44 && box.height >= 44);
      }
      await page.setViewportSize({ width: 375, height: 812 });
      await rooms.scrollIntoViewIfNeeded(); await noOverflow(); await shot('huafu-spa-rooms');
      await start('normal'); await loaded();
      await inspection();
      await page.locator('.manager-p0-area').first().waitFor();
      assert.equal(await rooms.count(), 0);
      assert.equal(await page.locator('.manager-p0-area').count(), 6);
    });

    await check('inspection-queue-groups-areas-and-binds-exact-photo', async () => {
      await start('inspection-backlog', 390); await loaded();
      await page.locator('.jade-focus-body img[src^="blob:"]').waitFor();
      assert.equal(await page.locator('.jade-focus-body img').evaluate(async image => { await image.decode(); return image.naturalWidth; }), 1);
      await page.getByRole('region', {name:'先办事项'}).waitFor();
      await tab('门店');
      await page.getByRole('button',{name:'区域巡检',exact:true}).click();
      const card = page.getByRole('region', { name: '区域巡检安排' });
      await card.getByText('2 个区域 · 3 张需整改 · 1 张需补拍').waitFor();
      await card.getByText('12 个区域待拍').waitFor();
      assert.equal(await card.locator('img').count(), 0);
      for (const width of [320, 390, 768]) {
        await page.setViewportSize({width,height:812});
        await noOverflow();
        for (const row of await card.getByRole('button').all()) assert.ok((await row.boundingBox()).height >= 44);
      }
      await page.setViewportSize({width:390,height:812});
      await card.scrollIntoViewIfNeeded();
      await card.screenshot({path:path.join(out, 'inspection-agenda-card.png'), animations:'disabled'});
      report.screenshots.push('inspection-agenda-card.png');
      await card.getByRole('button', { name: /去处理/ }).click();
      const queue = page.getByRole('region', { name:'本店待处理巡检' });
      await queue.getByRole('button', {name:'待处理 4'}).waitFor();
      assert.equal(await queue.getByRole('button', {name:/打水房/}).count(),1);
      await queue.getByRole('button', {name:/打水房/}).click();
      await queue.getByRole('button', {name:/2026-11-07 · 照片 2 · 需补拍/}).click();
      const detail = queue.getByRole('region', {name:'打水房照片详情'});
      await detail.getByText('对准水槽左角复拍').waitFor();
      const original = detail.getByRole('img', {name:'打水房原图'});
      assert.ok((await original.boundingBox()).width >= 100);
      await original.click();
      await page.locator('.ant-image-preview-img').waitFor();
      await page.keyboard.press('Escape');
      await noOverflow(); await shot('inspection-selected-photo');
      await context.grantPermissions(['camera'], {origin});
      await detail.getByRole('button',{name:'现场复拍'}).click();
      await page.getByRole('button',{name:'拍摄并保存'}).click();
      await detail.getByRole('heading',{name:'打水房 · 复查中'}).waitFor();
      await detail.getByRole('button',{name:'继续处理其他区域'}).click();
      await queue.getByRole('button',{name:'待处理 3'}).waitFor();
      await queue.getByRole('button',{name:/打水房.*2 张/}).click();
      assert.equal(await queue.getByRole('button',{name:/照片 2 · 需补拍/}).count(),0);
      await queue.getByRole('button',{name:/2026-11-07 · 照片 1 · 需整改/}).waitFor();
      await page.locator('.manager-p0-back').click();
      await card.getByText('2 个区域 · 3 张需整改').waitFor();
      await card.getByRole('button',{name:/去拍摄/}).click();
      const filters = page.getByRole('group',{name:'筛选拍摄点'});
      const missing = filters.getByRole('button',{name:/待拍/});
      assert.equal(await missing.getAttribute('aria-pressed'),'true');
      assert.equal((await missing.innerText()).replace(/\s/g,''),'待拍12');
      assert.equal(await page.locator('.manager-p0-area').count(),12);
      assert.equal(await queue.count(),0);
      await start('inspection-backlog', 390, '/technician/store?inspection=404'); await loaded();
      await queue.getByRole('heading',{name:'仓库 · 需整改'}).waitFor();
      await start('inspection-backlog', 390, '/technician/store?inspection=9999'); await loaded();
      await queue.getByText('这张照片已不在本店待办列表。').waitFor();
      assert.equal(await queue.getByRole('button',{name:'现场复拍'}).count(),0);
    });

    await check('inspection-ai-automatic-current-and-past-photos', async () => {
      await start('inspection-ai', 375, '/technician/store?inspection=101'); await loaded();
      assert.equal(await page.getByRole('button', { name: '整改复查', exact: true }).getAttribute('aria-pressed'), 'true');
      await page.getByRole('button', { name: '今日巡检', exact: true }).click();
      await page.getByRole('heading', { name: '拍摄进度' }).waitFor();
      await page.getByRole('button', { name: '卫生间照片与审核' }).click();
      const area = page.getByRole('region', { name: '卫生间已拍照片' });
      await area.getByText('等待自动审核').waitFor();
      assert.equal(await page.getByRole('button', { name: /审核这张照片|重试初审|送审/ }).count(), 0);
      await area.getByText('AI 审核 · 需整改').waitFor({ timeout: 26000 });
      await area.getByText('洗手台左侧 · 台面散落纸巾').waitFor();
      await area.getByText('清走纸巾后擦净台面').waitFor();
      await noOverflow(); await shot('inspection-automatic-result');
      assert.equal(await area.getByRole('button', { name: /保存更正|结果有误/ }).count(), 0);
      assert.equal(await area.getByRole('button', { name: '更换卫生间第 1 张' }).count(), 0);
      await area.getByRole('button', { name: '查看这张照片的整改记录' }).click();
      const tasks = page.getByRole('region', { name: '本店待处理巡检' });
      await tasks.getByRole('heading', { name: '卫生间 · 需整改' }).waitFor();
      await context.grantPermissions(['camera'], { origin });
      await tasks.getByRole('button', { name: '现场复拍' }).click();
      await page.getByRole('button', { name: '拍摄并保存' }).click();
      await tasks.getByText('卫生间 · 复查中').waitFor();
      await tasks.getByRole('button', { name: '继续处理其他区域' }).waitFor();
      await tasks.getByRole('status').filter({ hasText: '卫生间复查通过，已结案。' }).waitFor({ timeout: 26000 });
      await page.getByRole('button', { name: '今日巡检', exact: true }).click();
      await page.getByRole('button', { name: '卫生间照片与审核' }).click();
      await area.getByText('复查通过 · 已结案').waitFor();
      await area.getByText('AI 审核 · 需整改').waitFor();
      await noOverflow(); await shot('inspection-original-and-verified-recapture');
      await page.getByRole('button', { name: '历史巡检', exact: true }).click();
      const history = page.getByRole('region', { name: '历史巡检照片' });
      const day = history.getByLabel('巡检日期');
      assert.equal(await day.inputValue(), '2026-11-08');
      assert.equal(await history.getByRole('button', { name: '后一天' }).isDisabled(), true);
      await history.getByRole('button', { name: '前一天' }).click();
      assert.equal(await day.inputValue(), '2026-11-07');
      await history.getByRole('button', { name: '后一天' }).click();
      await history.getByText('等待自动审核').waitFor();
      assert.equal(await history.getByRole('button', { name: /拍照|更换|送审|审核这张照片/ }).count(), 0);
      await history.getByText('AI 审核 · 通过').waitFor({ timeout: 20000 });
      await history.getByText('接水台 · 水桶摆放整齐').waitFor();
      assert.match(await page.locator('aside').innerText(), /非白名单 0/);
    });

    await check('wecom-swipe-back-stays-in-manager', async () => {
      await start('normal'); await loaded(); await tab('门店');
      await page.goBack({ waitUntil: 'commit' }).catch(() => undefined);
      await page.getByRole('heading', {name:'今日',exact:true}).waitFor();
      await inspection(); await page.locator('.manager-p0-area').first().waitFor();
      await page.goBack({ waitUntil: 'commit' }).catch(() => undefined);
      await page.getByRole('heading', {name:'门店',exact:true}).waitFor();
      assert.equal(await page.getByText('登录移动工作台').count(), 0);
    });

    for (const [scenario, shop, areas] of [['agenda', 1, 6], ['huafu-inspection', 2, 12]]) {
      await check('jade-four-destinations-store-' + shop, async () => {
        await start(scenario, 390); await loaded();
        await page.locator('.daily-work').waitFor();
        await noOverflow(); await shot('jade-' + shop + '-today');
        await tab('会员与券');
        if (shop === 1) {
          await page.getByText('样本会员1', {exact:true}).click();
          await page.getByText('继续观察', {exact:true}).waitFor();
          await page.getByText('合成项目1-1',{exact:false}).waitFor();
          await page.getByLabel('本店消费记录').getByRole('button',{name:'下一页'}).click();
          await page.getByText('合成项目1-6',{exact:false}).waitFor();
          await page.getByText('本店回访与复购',{exact:true}).click();
          await page.getByText(/30 天内复购.*25.0%/).waitFor();
        }
        await page.getByRole('button', {name:/查看记录/}).click();
        await page.getByText('暂无本系统的营销短信回执', {exact:false}).waitFor();
        await noOverflow(); await shot('jade-' + shop + '-members');
        await page.getByRole('button', {name:'券记录',exact:true}).click();
        await page.getByRole('group', {name:'券记录筛选'}).waitFor();
        await tab('技师');
        if (shop === 1) {
          await page.getByText('合成学习技师',{exact:true}).waitFor();
          await page.getByRole('button',{name:'只看未完成'}).click();
          await page.getByText('合成学习技师',{exact:true}).waitFor();
        } else await page.getByText('今日尚未排课',{exact:true}).waitFor();
        await noOverflow(); await shot('jade-' + shop + '-team');
        await tab('门店');
        assert.equal(await page.getByRole('region',{name:'区域巡检安排'}).count(),0);
        await page.getByRole('button',{name:'区域巡检',exact:true}).click();
        await page.getByText('全部 ' + areas + ' 区',{exact:true}).waitFor();
        assert.equal(await page.locator('.jade-products').count(),0);
        await page.getByRole('button',{name:'区域货架',exact:true}).click();
        await page.getByText('测试耗材',{exact:true}).waitFor();
        await noOverflow(); await shot('jade-' + shop + '-store');
        await page.getByText('测试耗材',{exact:true}).click();
        await page.getByRole('dialog').waitFor();
      });
    }

    await check('team-overview', async () => {
      await start('normal'); await loaded(); await tab('技师');
      await page.getByRole('button', {name:'本周学习与考核'}).click();
      await page.locator('.manager-p0-tech').first().waitFor();
      assert.equal(await page.locator('.manager-p0-tech').count(), 2);
      assert.match(await page.locator('.manager-p0-page').innerText(), /学习与考核|待总部抽检|待跟进/);
      await shot('team-375');
    });

    await check('positions-readonly', async () => {
      await start('positions'); await loaded(); await positions();
      await page.locator('.manager-position-card').first().waitFor();
      assert.equal(await page.locator('.manager-position-card').count(), 25);
      assert.equal(await page.locator('.manager-position-view').getByRole('button', { name: /安排座位|开始服务|结束服务/ }).count(), 0);
      const card = page.getByRole('button', { name: '查看2号沙发详情', exact: true });
      await card.scrollIntoViewIfNeeded();
      await noOverflow(); await shot('positions-375');
      await card.click(); await page.locator('.ant-drawer-content').waitFor();
      for (const name of ['确认选单', '取消选单', '安排座位', '开始服务', '结束服务']) {
        assert.equal(await page.locator('.ant-drawer-content').getByRole('button', { name, exact: true }).count(), 0);
      }
      await page.keyboard.press('Escape');
    });

    await check('positions-empty-and-error', async () => {
      await start('positions-empty'); await loaded(); await positions();
      await page.getByText('尚未配置服务位', { exact: true }).waitFor();
      await start('positions-error'); await loaded(); await positions();
      await page.getByText('座位加载失败', { exact: true }).waitFor();
    });

    await check('manager-callback-retains-technician', async () => {
      await start('callback', 375, '/technician/wecom/complete');
      await page.waitForURL('**/technician/store'); await loaded();
      assert.deepEqual({ manager: (await slots()).manager, technician: (await slots()).technician }, { manager: true, technician: true });
    });

    await check('logout-and-technician-isolation', async () => {
      await start(); await loaded(); await tab('技师'); await page.getByText('更多', { exact: true }).click();
      await page.getByRole('button', { name: '退出登录', exact: true }).click();
      await page.waitForURL('**/technician/store/login');
      assert.equal((await slots()).manager, false);
      assert.equal((await slots()).technician, true);
      assert.equal(await page.locator('.manager-p0-page').count(), 0);
    });

    await check('desktop-entry-is-explicit', async () => {
      await start(); await loaded(); await tab('技师'); await page.getByText('更多', { exact: true }).click();
      await page.getByRole('button', { name: '电脑后台', exact: true }).click();
      await page.waitForURL('**/admin/#/today');
      assert.equal((await slots()).manager, true);
      assert.equal((await slots()).trustedDeparture, true);
    });

    assert.deepEqual(report.unexpectedRequests, [], 'Only loopback assets are permitted; no real API calls');
    assert.deepEqual(report.pageErrors, [], 'No browser runtime errors');
    report.passed = report.cases.every((item) => item.passed);
  } catch (error) {
    report.failure = { phase, type: error.name, message: error.message.slice(0, 700) };
    if (page && !page.isClosed()) await shot('failure').catch(() => undefined);
  } finally {
    if (browserInstance) await browserInstance.close();
    await fs.writeFile(path.join(out, 'report.json'), JSON.stringify(report, null, 2) + '\n');
    console.log(JSON.stringify({ head, passed: report.passed, cases: report.cases.length, report: path.join(out, 'report.json'), failure: report.failure }));
    process.exitCode = report.passed ? 0 : 1;
  }
}

main().catch((error) => { console.error(error.message); process.exitCode = 1; });
