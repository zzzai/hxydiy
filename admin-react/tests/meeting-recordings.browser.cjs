/* Run from admin-react with MEETING_TEST_PLAYWRIGHT pointing at the installed Playwright package. */
const assert = require('node:assert/strict');
const http = require('node:http');
const { build } = require('esbuild');
const { chromium } = require(process.env.MEETING_TEST_PLAYWRIGHT || 'playwright');

(async () => {
  const bundle = await build({stdin:{contents:`
    import React from 'react'; import {createRoot} from 'react-dom/client';
    import {MemoryRouter} from 'react-router-dom';
    import Page from './src/technician/ManagerRecordingsPage';
    import {readDraft,readMeetingDraftStatus} from './src/technician/meetingDrafts';
    window.readDraft=readDraft; window.draftStatus=readMeetingDraftStatus;
    createRoot(document.getElementById('root')).render(<MemoryRouter><Page /></MemoryRouter>);`,
    resolveDir:process.cwd(),loader:'tsx'},bundle:true,write:false,jsx:'automatic',outdir:'out',
    define:{'process.env.NODE_ENV':'"production"'},logLevel:'silent'});
  const css=bundle.outputFiles.find(f=>f.path.endsWith('.css')).contents;
  const js = bundle.outputFiles.find(f => f.path.endsWith('.js')).contents;
  const server = http.createServer((req,res) => {
    if (req.url === '/bundle.js') {res.setHeader('Content-Type','text/javascript');res.end(js);}
    else if (req.url === '/bundle.css') {res.setHeader('Content-Type','text/css');res.end(css);}
    else if (req.url === '/technician/store/recordings') {res.setHeader('Content-Type','text/html; charset=utf-8');res.end('<html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/bundle.css"><div id="root"></div><script src="/bundle.js"></script></html>');}
    else {res.statusCode=404;res.end();}
  });
  await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
  const origin='http://127.0.0.1:'+server.address().port;
  let browser;
  try {
    browser = await chromium.launch({headless:true, ...(process.env.CHROME_BIN ? {executablePath:process.env.CHROME_BIN}:{}), args:['--no-sandbox','--autoplay-policy=no-user-gesture-required','--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream']});
    const context=await browser.newContext({viewport:{width:375,height:812}});
    await context.addInitScript(() => {
      if (!localStorage.getItem('hxy_admin_staff')) {
        localStorage.setItem('hxy_admin_staff',JSON.stringify({id:7,store_id:1,store_name:'合成门店',role:'manager'})); localStorage.setItem('hxy_admin_token','fixture-7');
      }
      if(sessionStorage.getItem('native-audio')==='1')return;
      window.opens=0; window.stops=0; window.frame=null; window.deny=false;
      Object.defineProperty(navigator,'mediaDevices',{value:{getUserMedia:async () => {
        if(window.deny) throw new Error('permission denied'); window.opens++;
        const track={stop(){window.stops++;}}; window.track=track; return {getTracks:()=>[track],getAudioTracks:()=>[track]};
      }}});
      window.AudioContext=class {
        sampleRate=16000; state='running'; destination={};
        async resume(){} async close(){}
        createMediaStreamSource(){return {connect(){},disconnect(){}};}
        createGain(){return {gain:{value:1},connect(){},disconnect(){}};}
        createScriptProcessor(){return window.frame={connect(){},disconnect(){},onaudioprocess:null};}
      };
      window.feed=(seconds)=>{
        if(!window.frame?.onaudioprocess) throw new Error('Microphone is not collecting');
        const pcm=new Float32Array(Math.round(seconds*16000)); for(let i=0;i<pcm.length;i++)pcm[i]=Math.sin(i*.12)*.3;
        window.frame.onaudioprocess({inputBuffer:{getChannelData:()=>pcm}});
      };
    });
    const sessions=new Map(), blobs=new Map(), errors=[], unexpected=[], puts=[];
    let day='2026-12-04', failFrom=-1, wrongReceipt=false, gone=false, goneReads=0, failPut=false, dropFinish=false, finishCount=0, legacy=false;
    const api='/api/v1/admin/v2/manager/daily/recordings';
    await context.route('**/*', async route => {
      const req=route.request(), url=new URL(req.url()), path=url.pathname;
      if(url.origin!==origin) {unexpected.push(url.origin);return route.abort();}
      if(!path.startsWith('/api/')) return route.continue();
      const token=req.headers().authorization;
      assert.ok(token==='Bearer fixture-7'||token==='Bearer fixture-8');
      const store=token.endsWith('8')?2:1;
      const json=(data,status=200)=>route.fulfill({status,json:data});
      if(path===api) {
        const date=url.searchParams.get('date')||day, items=[...sessions.values()].filter(r=>r.store_id===store&&r.business_date===date);
        return json({business_date:date,store_id:store,items,day_complete:items.some(r=>r.quality==='valid'),legacy_count:legacy?1:0,legacy_recordings:legacy?[{id:9,title:'历史晨会',created_at:'2026-12-03T03:00:00Z',duration_seconds:17,media:null,transcript_status:'transcribed',transcript_text:'合成历史文字稿'}]:[]});
      }
      if(path===api+'/start') {
        const {capture_id,parent_id}=req.postDataJSON();
        const row={capture_id,store_id:store,business_date:day,created_at:'2026-12-04T02:00:00Z',status:'open',quality:'pending',parts:[],evidence:[],reason:'',duration_seconds:0,parent_id,can_edit_capture:true,supports_actions:true};
        sessions.set(capture_id,row); return json(row);
      }
      if(path.startsWith(api+'/')) {
        const [id,action,num]=path.slice(api.length+1).split('/'), row=sessions.get(id);
        if(!row||row.store_id!==store)return json({},404);
        if(!action && gone){goneReads++;return json({},404);} if(!action)return json(wrongReceipt ? {...row,store_id:999} : row);
        if(action==='actions') {
          const choice={ref:'13',kind:'issue',title:'打水房 · 第1张',state:'fix',done:false,detail:'擦净水迹'};
          if(req.method()==='POST') {
            assert.deepEqual(req.postDataJSON(),{ref:'13',kind:'issue'});
            row.linked=true; return json(row);
          }
          return json({staff_id:store===1?7:8,store_id:store,items:row.linked?[{...choice,capture_id:id}]:[],choices:row.linked?[]:[choice]});
        }
        if(action==='parts') {
          if(failPut || (failFrom>=0 && +num>=failFrom))return route.abort();
          const raw=req.postDataBuffer(), at=raw.indexOf('RIFF');
          assert.ok(at>0); const bytes=raw.readUInt32LE(at+40); assert.equal(raw.readUInt32LE(at+24),16000);
          assert.equal(raw.readUInt16LE(at+22),1); assert.equal(raw.readUInt16LE(at+34),16);
          assert.ok(bytes>0 && bytes<=60*32000); assert.equal(raw.readUInt32LE(at+4),bytes+36);
          puts.push([id,+num,bytes]); const media_id=blobs.size+1; blobs.set(media_id,raw.subarray(at,at+44+bytes));
          if(!row.parts.some(p=>p.index===+num))row.parts.push({index:+num,media_id,url:'/api/v1/admin/media/'+media_id+'/content',duration_seconds:bytes/32000,asr_status:'transcribed'});
          return json(row);
        }
        if(action==='finish') {
          assert.equal(row.parts.length,req.postDataJSON().part_count);finishCount++;
          Object.assign(row,{status:'saved',quality:'review',reason:'需要回听',duration_seconds:row.parts.reduce((s,p)=>s+p.duration_seconds,0)});
          if(dropFinish){dropFinish=false;return route.abort();} return json(row);
        }
        const data=req.postDataJSON();
        if(action==='technical-issue'){(row.issues??=[]).push(data.code);return json(row);}
        if(action==='review'){row.quality=data.decision;row.evidence=[{...data,quote:''}];row.reason=data.note;return json(row);}
        if(action==='appeal'){row.appeal=data;return json(row);}
        if(action==='decision'){row.decision=data;return json(row);}
      }
      if(path.startsWith('/api/v1/admin/media/'))return route.fulfill({contentType:'audio/wav',body:blobs.get(+path.split('/')[5])});
      if(path==='/api/v1/admin/v2/manager/daily'){unexpected.push('legacy-mutating-read');return json({},405);}
      unexpected.push(path);return json({},404);
    });
    const page=await context.newPage();page.on('pageerror',e=>{ errors.push(e.message); console.error(e.message); });page.setDefaultTimeout(20000);
    const url=origin+'/technician/store/recordings';
    const button=(name,at=page)=>at.getByRole('button',{name:new RegExp(name+'$')});
    const prompt='录音不足 30 秒，仍然保存吗？';
    const feed=async (n,at=page)=>at.evaluate(n=>window.feed(n),n);
    const waitRecording=async(at=page)=>button('结束并保存',at).waitFor();
    const saveDone=async(at=page)=>{try {await at.getByText('录音已保存',{exact:true}).waitFor({timeout:35000});} catch(e){throw new Error('Missing exact save receipt: '+await at.locator('.meeting-capture').innerText()+'; finishes='+finishCount+'; '+e.message);}};
    await page.goto(url);await button('开始录音').click();await waitRecording();
    await feed(10);await button('结束并保存').dblclick({delay:5});
    await page.getByText(prompt,{exact:true}).waitFor();assert.equal(await page.evaluate(()=>window.stops),1);
    assert.equal(await page.evaluate(()=>window.frame.onaudioprocess),null);
    await button('继续录音').click();await waitRecording();await feed(20);
    dropFinish=true;await button('结束并保存').click();
    await page.getByRole('heading',{name:'待上传',exact:true}).waitFor();
    assert.equal(await page.getByText(prompt,{exact:true}).count(),0);
    await page.getByText(/尚未取得完整回执/).waitFor();await button('重试保存').waitFor();
    await page.reload();await saveDone(); assert.equal(finishCount,1);assert.equal(sessions.size,1);
    assert.equal([...sessions.values()][0].duration_seconds,30);
    console.log('PASS short stop/resume and exact 30 seconds; lost finish receipt reconciled after reload');
    await button('回听复核').click();await button('载入原音').click();const audio=page.getByLabel('会议原音');await audio.evaluate(el=>el.play());await audio.evaluate(el=>el.pause());
    await page.getByLabel('开始秒数').fill('1');await page.getByLabel('结束秒数').fill('4');await page.getByLabel('判定理由').fill('合成原声复核理由');
    await button('确认计入').click();await page.getByText('当日例会已计入',{exact:true}).waitFor();
    await page.getByText('关联本店事项',{exact:true}).click();
    await page.getByRole('button',{name:/打水房.*关联/}).click();
    await page.getByText('已完成 0 / 1',{exact:true}).waitFor();
    await page.reload();
    await page.getByText('已完成 0 / 1',{exact:true}).waitFor();
    await button('添加文字约定').click();await page.getByLabel('会议约定').fill('合成约定');await page.getByLabel('负责人').fill('合成负责人');await page.getByLabel('跟进日期').fill('2026-12-05');await button('提交约定').click();await page.getByText(/会议约定 · 合成约定/).waitFor();
    await button('申请复核').click();await page.getByLabel('原声位置和复核理由').fill('合成原声第一段');await button('提交申请').click();await page.getByText(/已申请复核 · 合成原声第一段/).waitFor();
    console.log('PASS authenticated audio playback, evidence interval, linked task, meeting decision and justified appeal');
    await button('开始录音').click();await waitRecording();await feed(5);
    await page.waitForFunction(async()=> (await window.readDraft('7/1'))?.chunks===1);
    assert.equal(await page.evaluate(()=>window.draftStatus(7,1,'2026-12-04')),'recording');
    const other=await context.newPage();await other.goto(url);await other.getByText('另一页面正在录音，请返回原页面操作。').waitFor();
    assert.equal(await other.evaluate(()=>window.opens),0);await other.close();
    await page.evaluate(()=>window.track.onended());await page.getByText(/录音已中断/).waitFor();
    await page.reload();await button('回听本机片段').click();
    assert.equal(await page.getByLabel('本机原音').evaluate(async a=>(await (await fetch(a.src)).blob()).size),160044);
    assert.equal(await page.evaluate(()=>window.opens),0);
    await page.evaluate(()=>{localStorage.setItem('hxy_admin_staff',JSON.stringify({id:8,store_id:2,store_name:'合成二店',role:'manager'}));localStorage.setItem('hxy_admin_token','fixture-8');window.dispatchEvent(new StorageEvent('storage',{key:'hxy_admin_token'}));});
    await button('开始录音').waitFor();assert.equal(await button('回听本机片段').count(),0);
    assert.equal(await page.getByText(/合成交接/).count(),0);
    await page.evaluate(()=>{localStorage.setItem('hxy_admin_staff',JSON.stringify({id:7,store_id:1,store_name:'合成门店',role:'manager'}));localStorage.setItem('hxy_admin_token','fixture-7');window.dispatchEvent(new StorageEvent('storage',{key:'hxy_admin_token'}));});
    await button('放弃草稿').click();await button('保留草稿').click();await button('继续录音').click();await waitRecording();
    const meeting=[...sessions.values()].at(-1);
    day='2026-12-05';
    for(let seconds=5;seconds<1350;seconds+=5){
      try { await feed(5); } catch(e) { throw new Error('Stopped at '+seconds+'s: '+(await page.locator('.meeting-capture').innerText())+' / '+JSON.stringify(await page.evaluate(()=>window.readDraft('7/1')))); } if(seconds%20===0)await page.evaluate(async count=>{
        const deadline=Date.now()+3000;
        while((await window.readDraft('7/1')).chunks<count){
          if(Date.now()>deadline)throw new Error('PCM checkpoint timed out');
          await new Promise(r=>setTimeout(r,5));
        }
      },seconds/5+1);
    }
    failFrom=1;await button('结束并保存').click();await page.getByRole('heading',{name:'待上传',exact:true}).waitFor().catch(async e=>{throw new Error('Queued capture state: '+await page.locator('.meeting-capture').innerText()+' '+e.message);});
    await page.getByText(/尚未取得完整回执/).waitFor();
    assert.equal(await page.evaluate(()=>window.draftStatus(7,1,'2026-12-05')),null);
    assert.equal(await page.evaluate(()=>window.draftStatus(7,1,'2026-12-04')),'pending');
    await page.reload();await page.getByRole('heading',{name:'待上传',exact:true}).waitFor();
    await page.getByText(/尚未取得完整回执/).waitFor();assert.equal(meeting.parts.length,1);failFrom=-1;wrongReceipt=true;
    await button('重试保存').click();await page.getByRole('heading',{name:'上传已暂停'}).waitFor();
    assert.equal(meeting.parts.length,1);wrongReceipt=false;
    await button('重新核对原会议').click();await saveDone();
    assert.equal(meeting.business_date,'2026-12-04');assert.equal(meeting.duration_seconds,1350);assert.equal(meeting.parts.length,23);
    assert.equal(puts.filter(p=>p[0]===meeting.capture_id).length,23);assert.equal(finishCount,2);
    assert.equal(await page.evaluate(()=>window.opens),0);
    console.log('PASS 22m30s / 43.2MB samples, 23 bounded WAV segments, offline resume, two tabs, interruption, store switch and original business date');
    await page.evaluate(()=>{window.deny=true;});await button('开始录音').click();await page.getByText(/无法使用麦克风/).waitFor();
    await button('放弃草稿').click();await button('确认放弃').click();await page.getByText('本机草稿已放弃').waitFor();
    await page.evaluate(()=>{window.deny=false;});await button('开始录音').click();await waitRecording();await button('结束并保存').click();await page.getByText(/没有采到可播放/).waitFor();
    await button('放弃草稿').click();await button('确认放弃').click();
    await button('开始录音').click();await waitRecording();await feed(5);
    await page.evaluate(async()=>{
      while(!(await window.readDraft('7/1')).samples)await new Promise(r=>setTimeout(r,10));
      const original=IDBObjectStore.prototype.add;
      IDBObjectStore.prototype.add=function(...args){
        if(this.name==='pcm')throw new DOMException('Synthetic quota','QuotaExceededError');return original.apply(this,args);
      };
    });
    await feed(5);await page.getByText(/无法继续存储录音/).waitFor();
    assert.equal(await page.evaluate(async()=>(await window.readDraft('7/1')).samples),80000);
    await button('回听本机片段').click();await page.getByLabel('本机原音').waitFor();await button('保存已有片段').click();await saveDone();
    assert.equal([...sessions.values()].at(-1).duration_seconds,5);
    assert.ok([...sessions.values()].some(r=>r.issues?.includes('local_storage')));
    await page.reload();await button('开始录音').click();await waitRecording();await feed(2);await button('结束并保存').click();await button('仍然保存').click();await saveDone();
    assert.equal([...sessions.values()].at(-1).duration_seconds,2);assert.equal([...sessions.values()].at(-1).quality,'review');
    console.log('PASS partial receipt resumed without reupload, wrong-store receipt rejected, quota loss retained only verified samples, optional 2-second save');
    gone=true;
    await button('开始录音').click();await waitRecording();await feed(3);await button('结束并保存').click();await button('仍然保存').click();
    await page.getByRole('heading',{name:'上传已暂停'}).waitFor();assert.equal(goneReads,1);await page.reload();
    await page.getByRole('heading',{name:'上传已暂停'}).waitFor();await page.evaluate(()=>window.dispatchEvent(new Event('online')));
    await button('清除本机草稿').click();await button('保留草稿').click();assert.equal(goneReads,1);
    await button('清除本机草稿').click();await button('确认放弃').click();await button('开始录音').waitFor();gone=false;
    await button('开始录音').click();await waitRecording();await feed(5);await button('结束并保存').click();await page.getByText(prompt,{exact:true}).waitFor();
    await page.evaluate(async()=>{
      const db=await new Promise((ok,no)=>{const r=indexedDB.open('manager-meeting-drafts-v1');r.onsuccess=()=>ok(r.result);r.onerror=()=>no(r.error);});
      await new Promise((ok,no)=>{const t=db.transaction(['drafts'],'readwrite'),s=t.objectStore('drafts'),r=s.get('7/1');
        r.onsuccess=()=>s.put({...r.result,expiresAt:Date.now()-1});t.oncomplete=ok;t.onabort=no;});db.close();
    });
    await page.reload();await button('开始录音').waitFor();
    const retained=await page.evaluate(async()=>{
      const db=await new Promise(ok=>{const r=indexedDB.open('manager-meeting-drafts-v1');r.onsuccess=()=>ok(r.result);});
      const count=await new Promise(ok=>{const r=db.transaction('pcm').objectStore('pcm').count();r.onsuccess=()=>ok(r.result);});db.close();return count;
    });
    assert.equal(retained,0);console.log('PASS permanent missing or wrong-store receipt pauses automatic retry, confirmed discard unblocks new meetings; expired draft and audio removed');
    legacy=true;await page.getByLabel('录音日期').fill('2026-12-03');await page.getByRole('heading',{name:'历史晨会'}).waitFor();
    await page.getByText('查看文字稿').click();await page.getByText('合成历史文字稿').waitFor();assert.equal(await button('开始录音').count(),0);
    assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true);
    legacy=false;await page.evaluate(()=>sessionStorage.setItem('native-audio','1'));await page.reload();
    await context.grantPermissions(['microphone'],{origin});await button('开始录音').click();await waitRecording();await page.waitForFunction(()=>document.querySelector('.manager-p0-recording strong')?.textContent==='00:01');
    await button('结束并保存').click();await button('仍然保存').click();await saveDone();
    assert.ok([...sessions.values()].at(-1).duration_seconds>=1);
    assert.deepEqual(unexpected,[]);assert.deepEqual(errors,[]);
    console.log('PASS real Chromium getUserMedia and Web Audio graph with synthetic device; no hardware microphone used');
    console.log('PASS permission denial, zero samples, deliberate discard and legacy date/transcript; no external requests');
  } finally { await browser?.close();server.close(); }
})().catch(error=>{console.error(error);process.exitCode=1;});
