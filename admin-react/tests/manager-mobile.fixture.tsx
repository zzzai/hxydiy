
import React, { useEffect, useState } from 'react';
import ReactDOM from 'react-dom/client';
import { App, ConfigProvider } from 'antd';
import { AxiosError } from 'axios';
import { client, getStaff, type InspectionIssue, type InspectionPhoto } from '../src/api';
import { commitStaffSession, getSessionEpoch } from '../src/wecomSession';
import { writeStaffSession } from '../src/staffSession';
import TechnicianMobileApp from '../src/technician/TechnicianMobileApp';

const fixtureFetch = window.fetch.bind(window);
const params = new URLSearchParams(location.search);
const scenario = params.get('scenario') || 'normal';
const technician = { id: 7, role: 'technician', technician_id: 7, store_id: 1, name: '合成技师', store_name: '合成门店' };
const manager = { id: 3, role: 'manager', technician_id: null, store_id: scenario === 'huafu-inspection' ? 2 : 1,
  name: '合成店长', store_name: scenario === 'huafu-inspection' ? '华富世家店' : '合成门店' };
const callback = scenario === 'callback' || scenario === 'callback-wait';
if (params.has('reset') || !sessionStorage.getItem('manager-fixture-ready')) {
  for (const key of ['hxy_admin_token', 'hxy_admin_staff', 'hxy_staff_auth_method', 'hxy_technician_token', 'hxy_technician_staff', 'hxy_technician_auth_method']) localStorage.removeItem(key);
  sessionStorage.removeItem('hxy_wecom_pending');
  writeStaffSession(localStorage, { token: 'synthetic-technician', staff: technician, authMethod: 'wecom' });
  if (!callback && scenario !== 'technician') writeStaffSession(localStorage, { token: 'synthetic-manager', staff: manager, authMethod: 'wecom' });
  if (callback) sessionStorage.setItem('hxy_wecom_pending', JSON.stringify({ entry_nonce: 'synthetic-nonce', attempt_id: 'synthetic-attempt', entry_path: '/technician/store/wecom' }));
  sessionStorage.setItem('manager-fixture-ready', '1');
  params.delete('reset');
  history.replaceState(null, '', location.pathname + '?' + params);
}
const stats = { reads: 0, writes: 0, technicianCalls: 0, unexpected: 0, oldReadReleased: false, mapReads: 0, mapPending: false, mapReleased: false };
const imageUrl = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jgggAAAAASUVORK5CYII=';
let uploadId = 20;
const backlog = scenario === 'inspection-backlog';
const inspectionAI = scenario === 'inspection-ai';
const inspectionDay = scenario === 'huafu-inspection' ? '2026-11-26' : '2026-11-09';
const inspectionAreas: { key: string; label: string; group?: 'spa_rooms'; photos: InspectionPhoto[] }[] = [
  ['restroom', '卫生间'], ['water_room', '打水房'], ['cashier', '收银台'],
  ['rest_area', '休息区'], ['foot_area', '足疗区'], ['herbal_prep', '煮药区'],
].map(([key, label], i) => ({ key, label, photos: !backlog && i < 3
  ? [{ id: i + 1, slot: 1, media_id: i + 1, reviewable: inspectionAI, media: { url: imageUrl } }] : [] }));

if (scenario === 'huafu-inspection' || backlog) {
  inspectionAreas.push({ key: 'warehouse', label: '仓库', photos: [] }, { key: 'shower_room', label: '淋浴间', photos: [] });
  for (const [key, label] of [['spa_banxia', '半夏'], ['spa_rendong', '忍冬'], ['spa_duruo', '杜若'], ['spa_qingdai', '青黛']]) {
    inspectionAreas.push({ key, label, group: 'spa_rooms', photos: [] });
  }
}

const pastArea = { key: 'water_room', label: '打水房', photos: [
  { id: 81, media_id: 81, slot: 1, reviewable: true, media: { url: imageUrl } } as InspectionPhoto,
] };
const reviewDue = new Map<number, number>();
function inspectionSnapshot(photo: InspectionPhoto) {
  if (!inspectionAI || photo.review?.state === 'done') return photo;
  const due = reviewDue.get(photo.media_id);
  if (due === undefined) reviewDue.set(photo.media_id, Date.now() + 1800);
  else if (Date.now() >= due) photo.review = { state: 'done', attempt: 1, manual_verdict: null,
    result: photo.id === 81
      ? { verdict: 'pass', location: '接水台', evidence: '水桶摆放整齐', action: '' }
      : { verdict: 'fix', location: '洗手台左侧', evidence: '台面散落纸巾', action: '清走纸巾后擦净台面' } };
  return { ...photo };
}

const issueCaptures = new Set<number>();
let correction: { id: number; submittedAt: number } | null = null;
function sampleIssue(photo: InspectionPhoto): InspectionIssue | null {
  if (photo.id !== 1 || photo.review?.result?.verdict !== 'fix') return null;
  const resolved = correction !== null && Date.now() - correction.submittedAt >= 1500;
  return {
    id: 101, slot: photo.slot, area: 'restroom', label: '卫生间', business_date: inspectionDay,
    status: correction ? resolved ? 'closed' : 'reviewing' : 'fix',
    original: photo.review.result, original_media: { url: imageUrl }, last_media: correction ? { url: imageUrl } : null,
    expected_review_id: correction?.id ?? 101, followup_count: correction ? 1 : 0,
    last_review: correction ? { state: resolved ? 'done' : 'pending', attempt: resolved ? 1 : 0,
      result: resolved ? { verdict: 'pass', location: '洗手台左侧', evidence: '原位置已清理', action: '' } : null,
      manual_verdict: null } : photo.review,
  };
}

function pendingPhoto(id: number, area: string, day: string, slot: number, status: InspectionIssue['status'], location: string): InspectionIssue {
  const original: InspectionIssue['original'] = { verdict: status === 'retake' ? 'retake' : 'fix',
    location, evidence: '现场照片需要复核', action: '对准' + location + '复拍' };
  return { id, business_date: day, area, label: inspectionAreas.find(a => a.key === area)!.label, slot, status,
    original, expected_review_id: id, followup_count: 0, original_media: {url:imageUrl}, last_media: null,
    last_review: { state: status === 'reviewing' ? 'pending' : status === 'unreviewed' ? 'failed' : 'done',
      attempt: 1, result: status === 'unreviewed' || status === 'reviewing' ? null : original, manual_verdict: null } };
}
const backlogIssues = backlog ? [
  pendingPhoto(401, 'water_room', '2026-11-07', 1, 'fix', '接水台'),
  pendingPhoto(402, 'water_room', '2026-11-07', 2, 'retake', '水槽左角'),
  pendingPhoto(403, 'water_room', '2026-11-06', 1, 'fix', '水房地面'),
  pendingPhoto(404, 'warehouse', '2026-11-06', 1, 'fix', '仓库入口'),
  pendingPhoto(405, 'shower_room', '2026-11-06', 1, 'reviewing', '淋浴间'),
  pendingPhoto(406, 'spa_qingdai', '2026-11-06', 1, 'unreviewed', '青黛'),
] : [];

const entries = Array.from({ length: 42 }, (_, i) => ({
  id: 'synthetic-selection-' + String(i + 1).padStart(4, '0'), store_id: 1,
  status: i < 27 ? 'submitted' : i < 36 ? 'confirmed' : 'cancelled',
  source: i % 2 ? 'personal_qr' : 'in_store', device_label: 'Synthetic device',
  customer: i % 3 ? null : { id: i + 1, nickname: '合成顾客' + (i + 1), phone: '138****0000', is_member: true },
  items: [{ name: i === 0 ? '招牌草本泡与肩颈背部放松服务（合成长项目名称）' : '招牌草本泡', quantity: 1 }, ...(i === 0 ? [{ name: '头疗', quantity: 1 }] : [])],
  pricing_snapshot: i === 2 ? null : { payable_total_cents: i === 1 ? 0 : 8900, applied_price_type: 'member' },
  submitted_at: '2026-10-20T10:00:00+08:00', created_at: '2026-10-20T09:58:00+08:00',
  needs_position_assignment: i % 2 === 0 && i < 36,
  position: i % 2 ? { room_id: i + 1, occupancy_id: i + 1, name: (i + 1) + '号沙发', status: 'in_service' } : null,
}));
const changes = [28, 29].map(n => ({ id: 'synthetic-change-' + n, state: 'awaiting_staff_confirmation',
  created_at: '2026-10-20T10:05:00+08:00',
  selection: { id: entries[n].id, source: entries[n].source, status: entries[n].status },
  revision: { id: 'synthetic-revision-' + n, revision_no: 2, added_items: [{ name: '头疗', quantity: 1 }], pricing: {} },
}));

type RecordedMeeting = { id: number; title: string; duration_seconds: number; created_at: string;
  media: { id: number; url: string }; transcript_status: string; transcript_text: string; error_message: string };
const recordingFixture = scenario.startsWith('recording');
const meetings: RecordedMeeting[] = [];
let uploadedAudio: Blob | null = null;
let simulatedLostReceipt = false;

let mapRevision = 0, holdNextMap = false, mapFailure = scenario === 'positions-error';
let releaseMap: (() => void) | undefined;
function positionFixture(storeId: number) {
  const total = scenario.startsWith('positions') ? 25 : 3;
  return Array.from({ length: total }, (_, i) => {
    const n = i + 1, id = 100 + n;
    const type = [4, 6, 7, 9].includes(n) ? 'bed' : [5, 8].includes(n) ? 'room' : 'sofa';
    const name = (storeId === 2 ? '二店·' : '') + n + (type === 'bed' ? '号床位' : type === 'room' ? '号房间' : '号沙发');
    const status = n === 4 ? 'post_service_present' : n === 5 ? 'cleaning' : n === 10 ? 'held' : n === 11 ? 'waiting_service' : 'in_service';
    const assigned = n === 1 && entries[0].position?.room_id === 101 && !entries[0].needs_position_assignment;
    const linked = assigned || (n >= 2 && n <= 11);
    const selectionId = assigned ? entries[0].id : 'synthetic-position-' + id + (n === 2 && mapRevision ? '-changed' : '');
    const selection = linked ? {
      id: selectionId, status: assigned ? entries[0].status : 'confirmed', source: 'in_store',
      items: assigned ? entries[0].items : [{ name: n === 8 || n === 9 ? '不应展示的错误关联项目' : n === 2 && mapRevision ? '新关联选单项目' : n === 2 ? '招牌草本泡与肩颈背部放松服务（合成长项目名称）' : '草本泡', quantity: 1, diy_preferences: ['肩颈多按一会'] }],
      pricing_snapshot: n === 7 ? null : { payable_total_cents: n === 6 ? 0 : 8900, applied_price_type: 'member' },
    } : null;
    return {
      id, name, customer_label: name, type, sort_order: n,
      state: assigned ? 'waiting_service' : linked ? status : 'available', operational_status: n === 3 ? 'maintenance' : 'active',
      occupancy: linked ? { id: 500 + n + (n === 2 ? mapRevision * 1000 : 0), store_id: storeId, room_id: id, active_room_id: n === 8 ? 999 : id,
        selection_session_id: selectionId, active_session_id: n === 9 ? undefined : selectionId, status: assigned ? 'waiting_service' : status } : null,
      selection,
    };
  });
}

let holdNextRead = false;
let releaseOld: (() => void) | undefined;
let completeCallback: (() => void) | undefined;
const wait = (ms: number) => new Promise(resolve => setTimeout(resolve, ms));
client.defaults.adapter = async config => {
  const path = config.url || '';
  const method = (config.method || 'get').toLowerCase();
  const fail = (status: number, message: string): never => {
    throw new AxiosError(message, 'SYNTHETIC_' + status, config, undefined, { status, statusText: 'Synthetic', headers: {}, config, data: { detail: { message } } });
  };
  const ok = (data: unknown) => ({ data: JSON.parse(JSON.stringify(data)), status: 200, statusText: 'OK', headers: {}, config });
  if (scenario === 'shelf-http' && path.startsWith('/admin/v2/manager/supply/')) {
    const target = new URL('/__stock_fixture' + path, location.origin);
    for (const [key, value] of Object.entries(config.params || {})) target.searchParams.set(key, String(value));
    const response = await fixtureFetch(target, {method, headers: {'Content-Type':'application/json'}, body: method === 'get' ? undefined : config.data});
    const result = await response.json();
    if (!response.ok) throw new AxiosError('Isolated stock HTTP', 'HTTP_' + response.status, config, undefined,
      {status:response.status, statusText:'Fixture HTTP', headers:{}, config, data:result});
    return ok(result);
  }
  if (method === 'get' && path.startsWith('/admin/v2/manager/supply/purchases/orders/')) return ok({purchase:null});
  if (method === 'get' && path === '/admin/v2/manager/supply/inventory') return ok({
    store_id:getStaff()!.store_id, business_day:inspectionDay, as_of:inspectionDay, rows:[], recent_guests:[],
  });
  if (method === 'get' && path === '/staff-workbench/capabilities') {
    const staff = getStaff();
    if (scenario === 'expired' || !staff) return fail(401, '合成会话已失效');
    return ok({ staff_id: staff.id, store_id: staff.store_id, training: false, feedback: false, followups: scenario.startsWith('agenda') });
  }
  if (path.startsWith('/technician/')) {
    ++stats.technicianCalls;
    if (getStaff()?.role !== 'technician') { ++stats.unexpected; return fail(403, '合成守卫：禁止店长调用技师接口'); }
    if (path === '/technician/me') return ok({ staff: technician, technician: { id: 7, name: '合成技师' } });
    if (path === '/technician/my-tasks') return ok({ items: [] });
    ++stats.unexpected; return fail(403, '合成守卫：未列入白名单');
  }
  if (method === 'get' && path === '/admin/media/8101/content' && backlog) {
    if (config.headers.Authorization !== 'Bearer synthetic-manager') return fail(401, 'Missing manager session');
    const data = await (await fixtureFetch(imageUrl)).blob();
    return { ...ok(null), data };
  }
  if (method === 'get' && /^\/admin\/v2\/manager\/member-profile\/(13|19)$/.test(path)) {
    const store = getStaff()!.store_id;
    const offset = Number(config.params?.offset || 0);
    if (scenario === 'agenda-profile-race' && store === 1) await wait(1800);
    return ok({store_id:store, member_id:Number(path.split('/').at(-1)), through:'2026-12-12', since:'2026-10-01',
      visit_days:6, total:6, has_conflicts:false, items:Array.from({length:offset ? 1 : 5}, (_, i) => ({
        projects:[{name:'合成项目' + store + '-' + (offset + i + 1), quantity:1}], settled_cents:offset ? 0 : 7900,
        occurred_at:'2026-11-12T04:00:00+00:00'}))});
  }
  if (method === 'get' && path === '/admin/v2/manager/member-insights') return ok({
    outcomes:{identified:7, repeat_visitors:3, partial:true, return_7:{eligible:6, returned:2}, return_30:{eligible:5, returned:2},
      repeat_30:{eligible:4, returned:1}, retained_31_60:{eligible:0, returned:0}},
    store_id: getStaff()!.store_id, total: 1, coverage: null, items: [{id: 19, member: '样本会员' + getStaff()!.store_id,
      cards:['annual'], stage:'card_only', strategy:'observe', visit_days:0, latest:null}]});
  if (method === 'get' && path === '/admin/v2/manager/coupons/history') return ok({
    summary: {issued:0,redeemed:0,unused:0,locked:0,expired:0}, items:[], next_offset:null});
  if (method === 'get' && path === '/admin/v2/manager/daily/recordings/work/actions') return ok({staff_id:getStaff()!.id, store_id:getStaff()!.store_id, items:[], choices:[]});
  if (method === 'get' && path === '/staff-learning/progress-board') return ok({rows:[]});
  if (method === 'get' && path === '/staff-learning/bootstrap') {
    const staff = getStaff()!;
    return ok({actor:{id:staff.id,storeId:staff.store_id,role:'manager',name:staff.name},learningToday:inspectionDay,roster:[],courses:[],
      assignments:[],dailyTasks:staff.store_id === 1 ? [{id:'only-this-store',dailyPlanId:'synthetic-day-plan',dailyStatus:'not_started',learningDate:inspectionDay,
        storeId:staff.store_id,staffId:11,staffName:'合成学习技师',courseId:'synthetic',courseVersion:'1',attempts:[],sectionsRead:[]}] : []});
  }
  if (method === 'get' && path === '/admin/v2/manager/today') {
    const staff = getStaff()!;
    const snapshot = {staff_id: staff.id, store_id: staff.store_id, store_name:staff.store_name, business_date: inspectionDay, as_of: inspectionDay + 'T10:00:00+08:00',
      areas: inspectionAreas.filter(a => !a.photos.length).map(({key,label}) => ({key,label})),
      checklist: inspectionAreas.map(area => ({key:area.key,label:area.label,group:area.group === 'spa_rooms' ? 'spa' : 'public',photographed:!!area.photos.length})),
      issues: staff.store_id === 1 ? backlogIssues.map(issue => ({id:issue.id,area:issue.area,label:issue.label,status:issue.status,image_url:'/api/v1/admin/media/8101/content',...issue.original})) : [],
      followups_available: scenario.startsWith('agenda'), followups: scenario.startsWith('agenda') ? [{id:'scoped-' + staff.store_id, version:1, status:'pending', owned:true, available:true,
        owner_role:'manager', owner_label:staff.name, member_label:'约定顾客' + staff.store_id, reason:'核对已约时间',
        due_at:inspectionDay + 'T09:00:00+08:00', channel:'in_person'}] : []};
    if (scenario === 'agenda-race' && staff.store_id === 1) await wait(2000);
    return ok(snapshot);
  }
  if (method === 'get' && path === '/admin/v2/manager/daily/recordings') {
    const staff = getStaff()!;
    return ok({store_id:staff.store_id, business_date: inspectionDay, day_complete: scenario.startsWith('agenda'),
      legacy_count:0, items: scenario.startsWith('agenda') ? [{capture_id:'saved',store_id:staff.store_id,business_date:inspectionDay,
        status:'saved',quality:'valid',parts:[],evidence:[],decision:{note:'核对当班用品',owner:'当班店长',due:inspectionDay}}] : []});
  }
  if (method === 'get' && path === '/admin/v2/manager/supply/shelf') return ok({
    store_id:getStaff()!.store_id,store_code:'synthetic',available:true,stale:false,as_of:inspectionDay+'T10:00:00+08:00',
    products: config.params?.summary ? [] : [{code:'P1',name:'测试耗材',spec:'50g',unit:'盒',category:'护理',image:null}],
    orders:scenario.startsWith('agenda') ? [{number:'测试供货单',status:'SHIPPED',updated_at:inspectionDay,
      lines: config.params?.summary ? [] : [{name:'测试耗材',code:'P1',unit:'盒',ordered:2,shipped:2}]}] : []});
  if (method === 'get' && path === '/admin/v2/users') return ok({items:[{id:13,nickname:'合成会员',phone_masked:'138****1234',has_store_membership:true}],total:1});
  if (method === 'get' && path === '/admin/v2/users/13/membership-entitlements') return ok({active:true,store_id:getStaff()!.store_id,
    legacy_active:true,cards:[{card_type:'stored', state:'active', balance_status:'observed',
      recorded_at:'2026-12-12T18:13:00Z', balance_cents:0, balance_realtime:false}]});
  if (path === '/admin/login') return ok({ token: 'synthetic-manager', staff: { ...manager, role: 'store_manager' }, workspaces: [], selector_token: null });
  if (scenario === 'expired') return fail(401, '合成会话已失效');
  if (method === 'get' && path === '/admin/v2/service-anomalies') return ok({ items: [], total: 0 });
  if (method === 'post' && path === '/admin/v2/service-anomalies/sync') return ok({ detected: 0, created: 0, updated: 0, reopened: 0 });
  if (method === 'get' && ['/admin/exceptions', '/admin/v2/feedback'].includes(path)) return ok({ items: [] });
  if (method === 'get' && path === '/admin/v2/manager/service-orders') return ok({ status: config.params?.status, items: [], total: 0 });
  if (method === 'get' && path === '/admin/v2/manager/unassigned-services') return ok({ items: [], total: 0 });
  if (method === 'get' && path === '/admin/v2/manager/workbench') return ok({
    record_follow_up: { window_days: 30, pending_count: 0, technicians: [] },
    store_id: 1,
    generated_at: '2026-10-21T00:00:00Z',
    summary: { today_orders: scenario === 'empty' ? 0 : 3, in_service: scenario === 'empty' ? 0 : 1, pending_checkout: scenario === 'empty' ? 0 : 1, attention: scenario === 'empty' ? 0 : 1 },
    attention: scenario === 'empty' ? [] : [{ key: 'addon', label: '顾客加选待处理', count: 1 }],
  });
  if (recordingFixture) {
    if (method === 'post' && path === '/admin/media') {
      const file = config.data.get('file');
      if (!(file instanceof Blob) || file.size <= 44 || config.data.get('purpose') !== 'meeting_audio') return fail(400, 'Expected recorded WAV');
      uploadedAudio = file;
      return ok({ id: 9021 });
    }
    if (method === 'get' && path === '/admin/media/9021/content' && uploadedAudio) {
      return { data: uploadedAudio, status: 200, statusText: 'OK', headers: {}, config };
    }
    if (method === 'post' && path === '/admin/v2/manager/daily/meeting') {
      const body = JSON.parse(config.data);
      if (body.media_id !== 9021 || !uploadedAudio || body.duration_seconds < 1) return fail(400, 'Invalid WAV reference');
      meetings.push({ id: 600 + meetings.length, title: body.title, media: { id: body.media_id, url: '/api/v1/admin/media/9021/content' },
        duration_seconds: body.duration_seconds, created_at: '2026-11-09T01:00:00Z', transcript_status: 'failed', transcript_text: '', error_message: 'Synthetic ASR failure' });
      if (!simulatedLostReceipt) { simulatedLostReceipt = true; return fail(503, 'Synthetic lost save receipt'); }
      return ok({ meetings });
    }
    if (method === 'post' && path === '/admin/v2/manager/daily/meetings/600/retry-transcribe') {
      meetings[0].transcript_status = 'transcribed'; meetings[0].transcript_text = '晨会测试文字稿';
      return ok({ ok: true });
    }
    if (method === 'get' && path === '/admin/v2/manager/daily' && config.params?.date) {
      return ok({ business_date: config.params.date, meetings: config.params.date === '2026-11-09' ? meetings : [], areas: [], completion: {} });
    }
  }
  if (scenario === 'history-without-today' && method === 'get' && path === '/admin/v2/manager/daily') {
    if (!config.params?.date) return fail(503, '合成今日巡检暂不可用');
    return ok({ business_date: config.params.date, inspection_ai_enabled: false, areas: [pastArea] });
  }
  if (inspectionAI && method === 'get' && path === '/admin/v2/manager/daily' && config.params?.date) {
    return ok({ business_date: config.params.date, inspection_ai_enabled: true,
      areas: [{ ...pastArea, photos: pastArea.photos.map(inspectionSnapshot) }], meetings: [], completion: { submitted: true } });
  }
  if (method === 'get' && path === '/admin/v2/manager/daily') return ok({
    inspection_ai_enabled: inspectionAI, business_date: inspectionDay, checkin_id: 1, status: 'draft', submitted_at: null, max_photos_per_area: 3,
    areas: inspectionAreas.map(area => ({ ...area, done: !!area.photos.length, photos: area.photos.map(photo => {
      const snapshot = inspectionSnapshot(photo);
      return { ...snapshot, issue: inspectionAI ? sampleIssue(snapshot) : null };
    }), photo: area.photos[0] || null })),
    open_issues: backlog && getStaff()!.store_id === 1 ? backlogIssues : inspectionAI ? inspectionAreas.flatMap(area => area.photos.map(sampleIssue))
      .filter(issue => issue && issue.status !== 'closed') : [],
    meetings, completion: { areas_done: inspectionAreas.filter(area => area.photos.length).length,
      areas_total: inspectionAreas.length, has_meeting: meetings.length > 0, submitted: false },
  });
  if (inspectionAI && method === 'post') {
    const match = path.match(/^\/admin\/v2\/manager\/daily\/photos\/(\d+)\/(review|manual-review)$/);
    if (match) {
      ++stats.unexpected;
      return fail(409, 'Only the automatic worker can review');
    }
    if (path === '/admin/v2/manager/daily/issues/101/followups') {
      const body = JSON.parse(config.data);
      if (body.expected_review_id !== 101 || !issueCaptures.has(body.media_id) ||
          body.capture_receipt !== 'fixture-' + body.media_id || correction) return fail(409, 'Stale or invalid recapture');
      correction = { id: body.media_id, submittedAt: Date.now() };
      return ok({ ok: true });
    }
  }
  if (backlog && method === 'post' && path === '/admin/v2/manager/daily/issues/402/followups') {
    const issue = backlogIssues.find(i => i.id === 402)!;
    const body = JSON.parse(config.data);
    if (getStaff()!.store_id !== 1 || issue.status !== 'retake' || body.expected_review_id !== issue.expected_review_id ||
        !issueCaptures.delete(body.media_id) || body.capture_receipt !== 'fixture-' + body.media_id) return fail(409, 'Wrong recapture');
    issue.status = 'reviewing';
    issue.followup_count += 1;
    issue.last_media = {url:imageUrl};
    issue.last_review = { state: 'pending', attempt: 0, result: null, manual_verdict: null };
    return ok({ok:true});
  }
  if ((scenario === 'inspection-photos' || scenario === 'huafu-inspection' || inspectionAI || backlog) && method === 'post') {
    if (path === '/admin/v2/manager/daily/camera-captures') {
      const frame = config.data.get('file');
      if (!frame || frame.type !== 'image/jpeg' || frame.size < 50) return fail(415, 'Missing camera frame');
      uploadId += 1;
      if (config.data.has('issue_id')) {
        if (config.data.get('issue_id') !== (backlog ? '402' : '101') || config.data.get('area') !== (backlog ? 'water_room' : 'restroom')
            || config.data.get('business_date') !== inspectionDay) return fail(409, 'Wrong issue');
        issueCaptures.add(uploadId);
      }
      return ok({ media_id: uploadId, capture_receipt: 'fixture-' + uploadId });
    }
    if (path === '/admin/v2/manager/daily/photos') {
      const body = JSON.parse(config.data);
      if (body.capture_receipt !== 'fixture-' + body.media_id) return fail(409, 'Missing capture receipt');
      const area = inspectionAreas.find(item => item.key === body.area);
      if (!area || body.business_date !== inspectionDay) return fail(422, 'Invalid area or day');
      if (body.mode === 'append' && area.photos.length < 3) {
        area.photos.push({ id: body.media_id, media_id: body.media_id, slot: area.photos.length + 1, media: { url: imageUrl },
          reviewable: inspectionAI, review: inspectionAI ? { state: 'pending', attempt: 0, result: null, manual_verdict: null } : null });
      } else if (body.mode === 'replace') {
        const target = area.photos.find(p => p.id === body.photo_id && p.media_id === body.expected_media_id);
        if (!target) return fail(409, 'Stale target');
        target.media_id = body.media_id;
        target.review = inspectionAI ? { state: 'pending', attempt: 0, result: null, manual_verdict: null } : null;
      } else return fail(409, 'Invalid operation');
      return ok({});
    }
  }
  if (method === 'get' && path === '/admin/v2/manager/daily/team') return ok({
    summary: { staff_count: 2, on_track: 1, overdue: 1 },
    technicians: [
      { staff_id: 7, name: '合成技师', role: 'technician', technician_id: 7, progress: 76, complete: false, overdue: false,
        learning: { assignment_id: 'synthetic-assignment', title: '草本泡脚', progress: 76 }, assessment: null },
      { staff_id: 8, name: '合成技师乙', role: 'technician', technician_id: 8, progress: 46, complete: false, overdue: true,
        learning: { assignment_id: 'synthetic-assignment-2', title: '足部精修', progress: 46 },
        assessment: { id: 1, course_name: '足部精修', kind: 'practical', result: 'passed', hq_status: 'pending', manager_confirmed_at: '2026-11-09T08:00:00Z', hq_note: '' } },
    ],
  });
  if (method === 'get' && path === '/admin/v2/selection-sessions') {
    ++stats.reads;
    if (scenario === 'error') return fail(503, '合成网络错误，请重试');
    const query = config.params || {}, page = Number(query.page || 1), page_size = Number(query.page_size || 20);
    const filtered = scenario === 'empty' ? [] : entries.filter(item => (!query.status || item.status === query.status) && (!query.needs_position_assignment || item.needs_position_assignment) && (!query.active_only || ['submitted', 'confirmed'].includes(item.status)));
    const response = ok({ items: filtered.slice((page - 1) * page_size, page * page_size).map(item => ({ ...item, store_id: getStaff()?.store_id || 1 })), total: filtered.length, page, page_size });
    if (scenario === 'race' && holdNextRead) {
      holdNextRead = false;
      await new Promise<void>(resolve => { releaseOld = () => { stats.oldReadReleased = true; resolve(); }; });
    }
    return response;
  }
  if (method === 'get' && path === '/admin/v2/selection-change-requests') return ok({ items: scenario === 'empty' ? [] : changes.filter(item => item.state === 'awaiting_staff_confirmation'), total: scenario === 'empty' ? 0 : changes.filter(item => item.state === 'awaiting_staff_confirmation').length });
  if (method === 'get' && path === '/admin/live-service-position-map') {
    ++stats.mapReads;
    if (mapFailure) return fail(503, '合成座位请求失败');
    const storeId = Number(getStaff()?.store_id || 1);
    const response = ok({ store_id: scenario === 'positions-wrong-store' ? 99 : storeId,
      positions: scenario === 'positions-empty' ? [] : positionFixture(storeId) });
    if (holdNextMap) {
      holdNextMap = false; stats.mapPending = true;
      await new Promise<void>(resolve => { releaseMap = () => { stats.mapPending = false; stats.mapReleased = true; resolve(); }; });
    }
    return response;
  }
  if (method === 'post' && path.startsWith('/admin/v2/selection-')) {
    ++stats.writes; await wait(150);
    if (scenario === 'conflict') return fail(409, '合成冲突：服务状态已变化，请核对后重试');
    if (scenario === 'forbidden') return fail(403, '合成权限拒绝');
    const parts = path.split('/'), id = parts[parts.length - 2], action = parts[parts.length - 1];
    const body = typeof config.data === 'string' ? JSON.parse(config.data) : config.data;
    const selection = entries.find(item => item.id === id), change = changes.find(item => item.id === id);
    if (selection) {
      if (action === 'confirm') selection.status = 'confirmed';
      else if (action === 'cancel') selection.status = 'cancelled';
      else if (action === 'assign-position' && body?.room_id === 101) {
        selection.needs_position_assignment = false;
        selection.position = { room_id: 101, occupancy_id: 501, name: '1号沙发', status: 'waiting_service' };
      } else return fail(400, '合成动作参数错误');
      const { position, needs_position_assignment, ...actionResponse } = selection;
      if (releaseOld) { setTimeout(releaseOld, 1500); releaseOld = undefined; }
      return ok(actionResponse);
    }
    if (change) {
      if (action === 'approve') {
        change.state = 'approved';
        const original = entries.find(item => item.id === change.selection.id)!;
        original.pricing_snapshot = { payable_total_cents: 11900, applied_price_type: 'member' };
      } else if (action === 'reject' && body?.reason?.trim()) change.state = 'rejected';
      else return fail(400, '合成拒绝原因不能为空');
      if (releaseOld) { setTimeout(releaseOld, 1500); releaseOld = undefined; }
      return ok(change);
    }
    return fail(404, '合成目标不存在');
  }
  ++stats.unexpected;
  return fail(403, '合成守卫：禁止非白名单请求');
};
globalThis.fetch = async input => {
  const path = String(input);
  if (path === '/api/v1/auth/wecom/exchange') {
    if (scenario === 'callback-wait') await new Promise<void>(resolve => { completeCallback = resolve; });
    else await wait(400);
    return new Response(JSON.stringify({ token: 'synthetic-manager', staff: { ...manager, role: 'store_manager' }, auth_method: 'wecom', selector_token: null, workspaces: [{ assignment_id: 3, role: 'store_manager', scope_type: 'store', scope_id: 1 }] }), { status: 200 });
  }
  if (path === '/api/v1/auth/wecom/authorize') return new Response(JSON.stringify({ detail: '合成环境不连接真实企业微信，请使用合成场景入口' }), { status: 503 });
  ++stats.unexpected;
  throw new Error('Synthetic fixture blocks external fetch');
};
function Fixture() {
  const [, refresh] = useState(0);
  useEffect(() => { const id = setInterval(() => refresh(v => v + 1), 500); return () => clearInterval(id); }, []);
  return <ConfigProvider theme={{ token: { colorPrimary: '#164f3c', borderRadius: 10 } }}><App>
    <aside data-fixture-controls style={{ padding: '8px 12px', background: '#fff4d9', color: '#57451a', fontSize: 11, overflowWrap: 'anywhere' }}>
      合成预览 · 不连接生产 · {scenario}<br />
      列表读取 {stats.reads} · 操作 {stats.writes} · 技师接口 {stats.technicianCalls} · 非白名单 {stats.unexpected} · 旧读释放 {String(stats.oldReadReleased)} · 座位读取 {stats.mapReads} · 座位挂起 {String(stats.mapPending)} · 座位释放 {String(stats.mapReleased)}
      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 6 }}>
        <a href="/technician/store?scenario=normal&reset=1">正常</a><a href="/technician/store?scenario=empty&reset=1">空列表</a><a href="/technician/store?scenario=error&reset=1">加载失败</a><a href="/technician/store?scenario=conflict&reset=1">操作冲突</a><a href="/technician/store?scenario=forbidden&reset=1">权限拒绝</a><a href="/technician/store?scenario=race&reset=1">慢读竞态</a><a href="/technician/store?scenario=expired&reset=1">会话失效</a><a href="/technician/wecom/complete?scenario=callback&reset=1">双身份回调</a><a href="/technician/wecom/complete?scenario=callback-wait&reset=1">回调等待</a><a href="/technician/today?scenario=technician&reset=1">技师</a>
        {scenario.startsWith('positions') && <>
          <button onClick={() => { holdNextMap = true; }}>挂起下次座位读取（合成）</button>
          <button onClick={() => { releaseMap?.(); releaseMap = undefined; }}>释放旧座位读取（合成）</button>
          <button onClick={() => { ++mapRevision; }}>更换座位选单（合成）</button>
          <button onClick={() => { mapFailure = false; }}>恢复座位读取（合成）</button>
          <a href="/fixture-left">离开座位（合成）</a>
        </>}
        {scenario === 'race' && <button onClick={() => { holdNextRead = true; }}>挂起下次列表读取（合成）</button>}
        {scenario === 'callback-wait' && <><button onClick={() => completeCallback?.()}>完成回调（合成）</button><a href="/fixture-left">离开回调（合成）</a></>}
        <button onClick={() => commitStaffSession({ token: 'synthetic-manager-2', staff: { ...manager, id: 4, store_id: 2, name: '另一位合成店长', store_name: '合成二店' }, auth_method: 'wecom' }, getSessionEpoch())}>换店长（合成）</button>
      </div>
    </aside>
    <TechnicianMobileApp />
  </App></ConfigProvider>;
}
ReactDOM.createRoot(document.getElementById('root')!).render(<React.StrictMode><Fixture /></React.StrictMode>);
