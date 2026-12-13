import test from 'node:test';
import assert from 'node:assert/strict';
import { comparePeriods, formatTrade, tradeComparison, metrics, type TradeInput } from '../src/pages/tradeComparison.ts';
import { dueForManager, type Followup } from '../src/technician/memberFollowups.ts';
import { learningQueue } from '../src/technician/learning/dailyLearningModel.ts';
import type { LearningAssignment, LearningCourse } from '../src/technician/learning/learningModel.ts';
import type { Trade } from '../src/pages/StoreTrade.tsx';

const today = '2026-12-14';
const asOf = today + 'T10:00:00+08:00';
const week = {start:'2026-12-07', through:'2026-12-13', bills:10, gross_cents:1290, card_cents:800,
  card_bills:2, project_bills:2, projects:{}, meituan:2, douyin:4, dual:1, meituan_cents:10, douyin_cents:35};
const prior = {...week, start:'2026-11-30', through:'2026-12-06', gross_cents:1200};
const valid = {recent:week, previous:prior, full:{...week,start:prior.start}} as Trade;
const shop: TradeInput = {store_id:1,name:'First',trade:valid};
const other: TradeInput = {store_id:2,name:'Second',trade:valid};

test('only complete adjacent weeks with compatible coverage can be combined', () => {
  const pair = tradeComparison([shop,other],asOf,'gross');
  assert.equal(pair.totals?.current,2580);
  assert.equal(pair.totals?.prior,2400);
  assert.equal(pair.totals?.period.lag,0);
  assert.equal(tradeComparison([shop,other],asOf,'group').totals?.current,10);
  assert.equal(metrics.other.read(week),490);
  assert.equal(tradeComparison([shop,shop],asOf,'bills').totals,undefined);
  const late = {...valid, recent:prior, previous:{...prior,start:'2026-11-23',through:'2026-11-29'},
    full:{...prior,start:'2026-11-23'}};
  assert.equal(comparePeriods(late,asOf).pair?.lag,7);
  const mixed = tradeComparison([shop,{...other,trade:late}],asOf,'bills');
  assert.equal(mixed.totals,undefined);
  assert.equal(mixed.rows[0].values?.current,10);
  assert.equal(tradeComparison([shop,{...other,trade:null}],asOf,'bills').totals,undefined);
});

test('missing facts, future dates, invalid overlap and short windows do not produce a comparison', () => {
  for (const recent of [null, {...week,dual:3}, {...week,card_cents:1291}, {...week,bills:NaN},
    {...week,through:'2026-12-31'}, {...week,start:'2026-12-06'}, {...week,start:'2026-11-31'}]) {
    assert.equal(comparePeriods({...valid,recent},asOf).pair,undefined);
  }
  assert.equal(comparePeriods({...valid,previous:{...prior,start:'2026-11-29',through:'2026-12-05'}},asOf).pair,undefined);
  assert.equal(comparePeriods(valid,'2026-12-13').pair,undefined);
  assert.equal(formatTrade(-102,'other',true),'−¥1.02');
  assert.equal(formatTrade(0,'gross'),'¥0.00');
  const empty = {...week,bills:0,gross_cents:0,card_bills:0,card_cents:0,meituan:0,douyin:0,dual:0};
  assert.equal(comparePeriods({...valid,recent:empty},asOf).pair?.recent.bills,0);
});

test('only personally owned active commitments due at the snapshot time count as manager actions', () => {
  const item = {available:true,owned:true,status:'pending',due_at:'2026-12-14T02:00:00Z'} as Followup;
  assert.equal(dueForManager(item,asOf),true);
  assert.equal(dueForManager({...item,status:'awaiting_reply'},asOf),true);
  for (const patch of [{status:'closed'}, {status:'stopped'}, {status:'replied'}, {owned:false},
    {available:false}, {due_at:null}, {due_at:'2026-12-14T02:00:01Z'}] as Partial<Followup>[]) {
    assert.equal(dueForManager({...item,...patch},asOf),false);
  }
});

const me = {id:1,storeId:1};
const active = {staffId:1,storeId:1,dailyPlanId:'one',id:'daily:one',learningDate:today,
  dailyStatus:'not_started',sectionsRead:[],attempts:[],assignedAt:today,courseId:'care',courseVersion:'1'} as LearningAssignment;
const courses = [{id:'care',version:'1'}] as LearningCourse[];

test('learning summary respects staff, store, version, date, read-only and actual completion', () => {
  const tasks = [active, {...active,staffId:2}, {...active,storeId:2}, {...active,readOnly:true},
    {...active,learningDate:'2026-12-15',overdue:true}, {...active,courseVersion:'0',dailyPlanId:'two'}];
  const queue = learningQueue(me,tasks,courses,today,new Map());
  assert.equal(queue.assigned,2);
  assert.equal(queue.completed,0);
  assert.equal(queue.next,active);
  assert.equal(queue.unresolved,true);
  assert.equal(learningQueue(me,[{...active,courseVersion:'0'}],courses,today,new Map()).next,undefined);
});

test('a submitted first attempt cannot stand in for practice, retest and field assessment', () => {
  const task = {...active,practiceVersion:'1',dailyStatus:'completed',attempts:[{correct:1,total:1}]} as LearningAssignment;
  const pending = learningQueue(me,[task],courses,today,new Map());
  assert.equal(pending.completed,0);
  assert.equal(pending.unresolved,true);
  assert.equal(pending.next,undefined);
  for (const stage of ['onsite','waiting','practice','retest','complete'] as const) {
    const queue = learningQueue(me,[task],courses,today,new Map([['one',stage]]));
    assert.equal(queue.completed,stage === 'complete' ? 1 : 0);
    assert.equal(queue.unresolved,false);
    assert.equal(queue.next,undefined);
  }
});
