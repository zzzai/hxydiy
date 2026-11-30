import assert from 'node:assert/strict';
import test from 'node:test';
import * as technicianMobile from '../src/technician/technicianMobile.ts';
import { TECHNICIAN_MOBILE_ROUTES, technicianAccountStatusLabel, technicianEmploymentStatusLabel, technicianActions, technicianBoardGroups, technicianOrderItemLabel, technicianPositionTone, technicianPriceLabel, technicianPriceLineValue, technicianPriceMode, technicianPriceModeLabel, technicianPriceTotalValue, technicianPricingLines, technicianPricingSummary, technicianStatusLabel } from '../src/technician/technicianMobile.ts';

test('移动技师端不再暴露会员码核验路由', () => {
  assert.deepEqual(TECHNICIAN_MOBILE_ROUTES, ['/technician/today', '/technician/customers', '/technician/learning', '/technician/services', '/technician/history', '/technician/me']);
});

test('隐藏会员码入口不扩大技师服务动作', () => {
  assert.deepEqual(technicianActions('membership_verify'), []);
  assert.equal((TECHNICIAN_MOBILE_ROUTES as readonly string[]).includes('/technician/member-verify'), false);
});

test('底部导航使用 basename 内部路径，避免重复拼接 technician 前缀', () => {
  assert.deepEqual(
    (technicianMobile as { TECHNICIAN_MOBILE_TAB_PATHS?: readonly string[] }).TECHNICIAN_MOBILE_TAB_PATHS,
    ['/today', '/customers', '/learning'],
  );
});

test('技师状态使用现场可理解文案', () => {
  assert.equal(technicianStatusLabel('available'), '空闲');
  assert.equal(technicianStatusLabel('waiting_service'), '待开始');
  assert.equal(technicianStatusLabel('in_service'), '服务中');
  assert.equal(technicianStatusLabel('post_service_present'), '已完成');
});

test('账号状态与服务状态分别映射，避免将 active 误显示为在岗', () => {
  assert.equal(technicianAccountStatusLabel('active'), '已启用');
  assert.equal(technicianAccountStatusLabel('disabled'), '已停用');
  assert.equal(technicianAccountStatusLabel('resigned'), '已离职');
  assert.equal(technicianEmploymentStatusLabel('available'), '空闲');
  assert.equal(technicianEmploymentStatusLabel('busy'), '服务中');
  assert.equal(technicianEmploymentStatusLabel('off'), '休息');
});

test('服务状态只显示允许的主操作', () => {
  assert.deepEqual(technicianActions('available'), []);
  assert.deepEqual(technicianActions('waiting_service'), ['confirm']);
  assert.deepEqual(technicianActions('in_service'), ['finish']);
  assert.deepEqual(technicianActions('post_service_present'), ['profile']);
  assert.deepEqual(technicianActions('released'), []);
});

test('店长默认进入门店工作台并保留自己的服务入口', () => {
  assert.equal(technicianMobile.technicianMobileHome('manager', null), '/store');
  assert.deepEqual(technicianMobile.technicianMobileTabs('manager', null), []);
  assert.equal(technicianMobile.technicianMobileHome('manager', 2), '/store');
  assert.deepEqual(technicianMobile.technicianMobileTabs('manager', 2), ['/today', '/customers', '/learning']);
  assert.equal(technicianMobile.technicianMobileHome('technician'), '/today');
  assert.deepEqual(technicianMobile.technicianMobileTabs('technician'), ['/today', '/customers', '/learning']);
});

test('同一服务动作重复点击只提交一次请求', async () => {
  const runner = (technicianMobile as any).createTechnicianActionRunner(() => 'stable-key');
  let resolveRequest!: (value: string) => void;
  let requests = 0;
  const request = () => {
    requests += 1;
    return new Promise<string>((resolve) => { resolveRequest = resolve; });
  };

  const first = runner.run('confirm', 12, request);
  const second = runner.run('confirm', 12, request);
  assert.equal(requests, 1);
  resolveRequest('ok');
  assert.deepEqual(await Promise.all([first, second]), ['ok', 'ok']);
});

test('服务动作失败后重试复用原幂等键', async () => {
  let generated = 0;
  const runner = (technicianMobile as any).createTechnicianActionRunner(() => `key-${++generated}`);
  const keys: string[] = [];
  const request = async (_occupancyId: number, key: string) => {
    keys.push(key);
    if (keys.length === 1) throw new Error('network lost');
    return 'ok';
  };

  await assert.rejects(() => runner.run('finish', 21, request), /network lost/);
  assert.equal(await runner.run('finish', 21, request), 'ok');
  assert.deepEqual(keys, ['key-1', 'key-1']);
});

test('服务位状态使用一眼可区分的颜色语义', () => {
  assert.equal(technicianPositionTone('available'), 'idle');
  assert.equal(technicianPositionTone('waiting_service'), 'waiting');
  assert.equal(technicianPositionTone('in_service'), 'serving');
  assert.equal(technicianPositionTone('post_service_present'), 'finished');
});

test('局部调理在订单中使用局部简称展示顾客选择的部位', () => {
  assert.equal(technicianOrderItemLabel({ name: '局部调理', code: 'hxy-jubu-30', diy_preferences: ['肩颈'] }), '局部：肩颈');
  assert.equal(technicianOrderItemLabel({ name: '局部调理', code: 'hxy-jubu-30', diy_preferences: ['腰臀', '腹部'] }), '局部：腰臀、腹部');
  assert.equal(technicianOrderItemLabel({ name: '草本泡脚', code: 'hxy-qiqing-30', diy_preferences: ['老姜'] }), '草本泡脚');
});

test('技师看板按沙发和房间分组，并按服务位数字顺序排列', () => {
  const groups = technicianBoardGroups([
    { occupancy_id: 5, room_type: 'sofa', room_name: '5号沙发' },
    { occupancy_id: 10, room_type: 'sofa', room_name: '10号沙发' },
    { occupancy_id: 2, room_type: 'bed', room_name: '包间 02 A 床' },
    { occupancy_id: 1, room_type: 'sofa', room_name: '1号沙发' },
    { occupancy_id: 3, room_type: 'bed', room_name: '包间 10 A 床' },
  ]);
  assert.deepEqual(groups.map((group) => group.label), ['沙发', '房间']);
  assert.deepEqual(groups[0].items.map((item) => item.room_name), ['1号沙发', '5号沙发', '10号沙发']);
  assert.deepEqual(groups[1].items.map((item) => item.room_name), ['包间 02 A 床', '包间 10 A 床']);
});

test('本人历史状态文案区分顾客确认与本次观察', () => {
  assert.equal((technicianMobile as any).technicianProfileStatusLabel('confirmed'), '顾客已确认');
  assert.equal((technicianMobile as any).technicianProfileStatusLabel('pending'), '本次观察');
});

test('本人历史摘要只输出强类型白名单字段且忽略嵌套敏感值', () => {
  const lines = (technicianMobile as any).technicianHistorySummaryLines({
    focus_areas: ['肩颈'], force_preference: '适中', service_adjustments: ['减轻力度', '放慢节奏'], occupation_contexts: ['久坐办公'],
    quote: '不得显示', phone: '13800000000', unknown: { secret: '不得显示' },
  });
  assert.deepEqual(lines, ['重点：肩颈', '力度：适中', '本次调整：减轻力度、放慢节奏']);
  assert.doesNotMatch(lines.join(''), /不得显示|13800000000|object Object/);
});

test('本人历史白名单键也拒绝错误类型、未知文案和电话文本', () => {
  const lines = (technicianMobile as any).technicianHistorySummaryLines({
    focus_areas: '肩颈',
    avoid_areas: [{ label: '腹部' }],
    force_preference: { value: '适中' },
    temperature_preference: '13800000000',
    occupation_contexts: ['久坐办公', '13800000000', '未知职业'],
    decision_priorities: ['品质', { secret: '价格' }],
    budget_preference: '年收入百万',
  });
  assert.deepEqual(lines, []);
  assert.doesNotMatch(lines.join(''), /13800000000|未知职业|年收入|object Object/);
});

test('本人历史空态按接口计数互斥分类', () => {
  assert.equal((technicianMobile as any).technicianHistoryEmptyState('all', 0), 'none');
  assert.equal((technicianMobile as any).technicianHistoryEmptyState('all', 2), 'legacy');
  assert.equal((technicianMobile as any).technicianHistoryEmptyState('confirmed', 2), 'filtered');
});

test('价格按元展示，并且只使用本单 applied_price_type 口径', () => {
  assert.equal(technicianPriceLabel(15900), '¥159');
  assert.equal(technicianPriceLabel(15950), '¥159.50');
  assert.equal(technicianPriceLabel(undefined), '—');
  assert.equal(technicianPriceMode({ applied_price_type: 'member' }), 'member');
  assert.equal(technicianPriceMode({ applied_price_type: 'store' }), 'store');
  assert.equal(technicianPriceMode({ applied_price_type: 'group' }), 'group');
  assert.equal(technicianPriceMode({ applied_price_type: null }), 'unknown');
  assert.equal(technicianPriceMode(undefined), 'unknown');
  assert.equal(technicianPriceModeLabel('member'), '会员价');
  assert.equal(technicianPriceModeLabel('store'), '门店价');
  assert.equal(technicianPriceModeLabel('group'), '团购价');
  assert.equal(technicianPriceModeLabel('unknown'), '价格类型待确认');
  assert.deepEqual(
    technicianPriceLineValue('member', { member_line_total_cents: 15900, store_line_total_cents: 19900 }),
    { amount_cents: 15900, pending_label: null },
  );
  assert.deepEqual(
    technicianPriceLineValue('store', { member_line_total_cents: 15900, store_line_total_cents: 19900 }),
    { amount_cents: 19900, pending_label: null },
  );
  assert.deepEqual(
    technicianPriceLineValue('unknown', { member_line_total_cents: 15900, store_line_total_cents: 19900 }),
    { amount_cents: null, pending_label: null },
  );
  assert.deepEqual(
    technicianPriceTotalValue('member', { member_total_cents: 15900, store_total_cents: 19900 }),
    { amount_cents: 15900, pending_label: null },
  );
  assert.deepEqual(
    technicianPriceTotalValue('store', { member_total_cents: 15900, store_total_cents: 19900 }),
    { amount_cents: 19900, pending_label: null },
  );
  assert.equal(technicianPricingSummary({ applied_price_type: 'member', member_total_cents: 15900, store_total_cents: 19900 }), '会员价 ¥159');
  assert.equal(technicianPricingSummary({ applied_price_type: 'store', member_total_cents: 15900, store_total_cents: 19900 }), '门店价 ¥199');
  assert.equal(technicianPricingSummary(null), '');
  assert.equal(technicianPricingLines({ lines: [{ name: '荷小推', quantity: 1 }] }).length, 1);
  assert.deepEqual(technicianPricingLines(undefined), []);
});
