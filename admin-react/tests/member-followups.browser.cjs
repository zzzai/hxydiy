// Isolated mobile component fixture. All API requests are intercepted locally.
const assert = require('node:assert/strict');
const http = require('node:http');
const path = require('node:path');
const fs = require('node:fs/promises');
const {build} = require('esbuild');
const {chromium} = require(process.env.PLAYWRIGHT_MODULE || 'playwright');

async function main() {
  const result = await build({
    stdin: {contents: `
      import React from 'react';
      import {createRoot} from 'react-dom/client';
      import Manager from './src/technician/ManagerFollowupPanel';
      import Technician from './src/technician/TechnicianFollowupPanel';
      const root = createRoot(document.getElementById('root'));
      window.showFollowups = (role, props) => root.render(role === 'manager' ? <Manager {...props}/> : <Technician {...props}/>);
      window.showFollowups('manager', {token:'store-A-manager'});
    `, loader:'tsx', resolveDir: path.resolve(__dirname, '..')},
    bundle:true, write:false, outfile:'fixture.js', jsx:'automatic', logLevel:'silent', define:{'process.env.NODE_ENV':'"production"'},
  });
  const artifacts = new Map(result.outputFiles.map(f => ['/' + path.basename(f.path), f.contents]));
  const server = http.createServer((request, response) => {
    const target = request.url.split('?')[0];
    if (artifacts.has(target)) {
      response.setHeader('Content-Type',target.endsWith('.css') ? 'text/css' : 'application/javascript');
      response.end(artifacts.get(target));
    } else if (target === '/') {
      response.setHeader('Content-Type','text/html; charset=utf-8');
      response.end('<meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/fixture.css"><main id="root"></main><script src="/fixture.js"></script>');
    } else { response.statusCode=404; response.end(); }
  });
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  const origin = 'http://127.0.0.1:' + server.address().port;
  const browser = await chromium.launch({headless:true, executablePath:process.env.PLAYWRIGHT_EXECUTABLE,
    args:['--disable-background-networking','--no-sandbox','--disable-dev-shm-usage']});
  try {
    const ctx = await browser.newContext({viewport:{width:375,height:812},serviceWorkers:'block'});
    const page = await ctx.newPage();
    const unexpected = [], pageErrors = [], writes = [], cases = [];
    page.on('pageerror',e => pageErrors.push(e.message));
    const task = {id:'00000000-0000-4000-8000-000000000001', version:1, status:'pending',
      member_label:'林女士', owner_label:'09号', owner_role:'technician', owned:true, available:true,
      reason:'上次约好的力度回访', channel:'phone', due_at:'2026-12-01T01:00:00Z'};
    let created = false, directMade = false, failedCompact = true, waitOld = null;
    let oldSeen;
    const waitingOld = new Promise(resolve => { oldSeen = resolve; });
    const response = body => ({status:200,json:body});
    await ctx.route('**/*', async route => {
      const req = route.request(), url = new URL(req.url());
      if (url.origin !== origin) {unexpected.push(url.origin);return route.abort();}
      if (!url.pathname.startsWith('/api/')) return route.continue();
      const token = req.headers().authorization;
      const prefix = '/api/v1/' + (url.pathname.includes('/admin/') ? 'admin/v2/manager' : 'technician') + '/member-followups';
      const endpoint = url.pathname.slice(prefix.length);
      if (req.method() === 'POST') {
        const write = {path:endpoint, key:req.headers()['idempotency-key'], body:req.postDataJSON()};
        writes.push(write);
        if (endpoint.endsWith('/draft')) {
          await new Promise(resolve => setTimeout(resolve,80));
          return route.fulfill(response({source:'ai',opening:'您好，上次约好聊聊力度。', question:'您觉得上次的力度怎么样？'}));
        }
        if (endpoint === '') {
          created = true;
          if (write.body.grant_id === 77) directMade = true;
          if (writes.filter(w => w.path === '').length === 1) return route.abort('connectionreset');
        } else if (endpoint.endsWith('/result')) {
          task.status = write.body.outcome;
          await new Promise(resolve => setTimeout(resolve,80));
        } else if (!endpoint.endsWith('/assign') && !endpoint.endsWith('/handoff')) {
          unexpected.push(url.pathname);
          return route.abort();
        }
        return route.fulfill(response({id:task.id,version:task.version}));
      }
      if (endpoint === '/grants/77') return route.fulfill(response(directMade ? {state:'existing',task_id:task.id} :
        {state:'available',grant:{id:77,label:'陈女士',channel:'in_person',confirmed_at:task.due_at,expires_at:'2026-12-03T05:00:00Z'}}));
      if (endpoint === '/options' || endpoint === '/assignees') return route.fulfill(response({
        grants:[{id:41,label:'林女士',channel:'phone',confirmed_at:task.due_at,expires_at:'2026-12-03T05:00:00Z'}],
        staff:[{id:8,label:'小郑',role:'technician'}],
      }));
      if (endpoint === '') {
        if (url.searchParams.has('due_only') && failedCompact) {
          failedCompact=false;
          return route.fulfill({status:503,json:{detail:'暂时无法取到回访'}});
        }
        if (token === 'Bearer store-B-tech') return route.fulfill(response({items:[],next_offset:null}));
        return route.fulfill(response({items:created ? [task] : [],next_offset:null}));
      }
      if (endpoint === '/notices/old-notice') {
        oldSeen();
        await new Promise(resolve => {waitOld=resolve;});
        return route.fulfill(response({...task,member_label:'上一店的顾客',reason:'上一店的资料',history:[]})).catch(() => {});
      }
      if (endpoint === '/' + task.id) return route.fulfill(response({...task,owned:!token.includes('manager'),contact:'13900000031',
        opening:'您好，上次和您约好想问问，那次服务之后您感觉怎么样？',
        history:[{kind:'created',note:'',actor_label:'测试店长',next_at:task.due_at,created_at:task.due_at}]}));
      unexpected.push(url.pathname);
      return route.abort();
    });
    await page.goto(origin);
    await page.getByText('本店还没有回访约定。').waitFor();
    await page.getByRole('button',{name:'建立回访约定'}).click();
    await page.getByLabel('本次服务').selectOption('41');
    await page.getByLabel('约定什么事').fill('上次约好的力度回访');
    await page.getByLabel('约定时间（北京时间）').fill('2026-12-01T10:30');
    await page.getByRole('button',{name:'建立约定',exact:true}).click();
    await page.getByRole('button',{name:'重试本次提交'}).click();
    await page.getByRole('button',{name:/林女士/}).waitFor();
    assert.equal(writes.length,2);
    assert.ok(writes[0].key);
    assert.deepEqual(writes[0],writes[1]);
    assert.equal(writes[0].body.due_at,'2026-12-01T02:30:00.000Z');
    cases.push('Manager creates the authorized appointment; lost response reuses the identical key and payload');
    await page.getByRole('button',{name:/林女士/}).click();
    await page.getByRole('button',{name:'调整负责人'}).click();
    await page.getByLabel('新负责人').selectOption('8');
    await page.getByLabel('交接原因').fill('由本店同事接手');
    await page.getByRole('button',{name:'确认交接'}).click();
    await page.getByText('已保存').waitFor();
    assert.deepEqual(writes.at(-1).body,{version:1,staff_id:8,reason:'由本店同事接手'});
    cases.push('Manager selects a named employee and records the transfer reason');
    const show = (role,props) => page.evaluate(([r,p]) => window.showFollowups(r,p), [role,props]);
    await show('technician',{token:'store-A-tech',compact:true});
    await page.getByRole('button',{name:'重试',exact:true}).click();
    const link = page.getByRole('link',{name:'打开回访'});
    await link.waitFor();
    assert.equal(await link.getAttribute('href'),'/technician/followups?task=' + task.id);
    assert.equal(await page.getByText('上次约好的力度回访').count(),1);
    cases.push('Today retries a failed due request and opens the specific technician task');
    await show('technician',{token:'store-A-tech',taskId:task.id});
    await page.getByLabel('本次结果').waitFor();
    assert.equal(writes.filter(w => w.path.endsWith('/draft')).length,0);
    await page.getByRole('button',{name:'用 AI 准备开场和问题'}).evaluate(button => {button.click();button.click();});
    await page.getByRole('button',{name:'采用到开场参考'}).click();
    assert.equal(await page.getByLabel('开场参考（可改）').inputValue(),'您好，上次约好聊聊力度。您觉得上次的力度怎么样？');
    assert.equal(writes.filter(w => w.path.endsWith('/draft')).length,1);
    cases.push('Opening the task performs no inference; the owner explicitly prepares and adopts two editable sentences');
    await page.getByLabel('本次结果').selectOption('awaiting_reply');
    await page.getByLabel('结果说明（选填）').fill('已联系，等回复');
    assert.equal(await page.getByRole('link',{name:'13900000031'}).getAttribute('href'),'tel:13900000031');
    await page.getByRole('button',{name:'保存结果'}).evaluate(button => {button.click();button.click();});
    await page.getByRole('button',{name:/已联系待回复/}).waitFor();
    assert.equal(writes.filter(w => w.path.endsWith('/result')).length,1);
    cases.push('Owner has the authorized channel; a double click registers a single contact action');
    await show('technician',{token:'store-A-tech',grantId:77});
    await page.getByText('陈女士',{exact:true}).waitFor();
    assert.equal(await page.getByLabel('查找已授权的服务').count(),0);
    await page.getByLabel('回访主题（选填）').selectOption('temperature');
    await page.getByLabel('约定什么事').fill('当面确认上次水温');
    await page.getByLabel('约定时间（北京时间）').fill('2026-12-02T12:10');
    await page.getByRole('button',{name:'建立约定',exact:true}).click();
    await page.getByText('已保存').waitFor();
    assert.equal(writes.at(-1).body.grant_id,77);
    assert.equal(writes.at(-1).body.reason_topic,'temperature');
    await show('technician',{token:'store-A-tech'});
    await page.getByRole('button',{name:/林女士/}).waitFor();
    await show('technician',{token:'store-A-tech',grantId:77});
    await page.getByRole('button',{name:'打开已有约定'}).click();
    await page.getByLabel('本次结果').waitFor();
    cases.push('A specific customer-authorized service creates a technician promise and revisiting offers the existing task');
    await show('technician',{token:'store-A-tech',deliveryId:'old-notice'});
    await waitingOld;
    await show('technician',{token:'store-B-tech'});
    await page.getByText('暂时没有分给你的回访。').waitFor();
    waitOld();
    await page.waitForTimeout(120);
    assert.doesNotMatch(await page.locator('main').innerText(),/上一店|林女士|13900000031/);
    await show('technician',{token:'store-B-tech',compact:true});
    await page.waitForTimeout(120);
    assert.equal(await page.locator('main').innerText(),'');
    cases.push('Switching stores discards late notice details; an empty compact queue occupies no space');
    await show('manager',{token:'store-A-manager'});
    await page.getByRole('button',{name:/林女士/}).waitFor();
    for (const width of [320,375,430]) {
      await page.setViewportSize({width,height:812});
      assert.ok(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    }
    if (process.env.EVIDENCE_DIR) await page.screenshot({path:path.join(process.env.EVIDENCE_DIR,'followup-manager.png')});
    assert.deepEqual(unexpected,[]);assert.deepEqual(pageErrors,[]);
    const report = {passed:true,synthetic:true,cases,viewportWidths:[320,375,430],unexpectedRequests:unexpected,pageErrors};
    if (process.env.EVIDENCE_DIR) await fs.writeFile(path.join(process.env.EVIDENCE_DIR,'browser.json'),JSON.stringify(report,null,2));
    console.log(JSON.stringify(report));
  } finally {
    await browser.close();
    await new Promise(resolve => server.close(resolve));
  }
}
main().catch(error => {console.error(error);process.exitCode=1;});
