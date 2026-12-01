import test from 'node:test';
import assert from 'node:assert/strict';
import { activityClock, idlePeriod } from '../src/technician/learning/learningActivity.ts';
import { followUpPlans, learnerTimes, scheduleRequestId, studyTime, type ActivityEvent, type BoardRow } from '../src/technician/learning/learningCycleModel.ts';
import { learningStats, selectDailyTasks } from '../src/technician/learning/dailyLearningModel.ts';
import type { LearningActor, LearningAssignment } from '../src/technician/learning/learningModel.ts';

const actor: LearningActor = { id: 12, role: 'manager', storeId: 2, name: 'Manager' };
const row: BoardRow = { plan_id: 'old', staff_id: 21, staff_name: 'Learner', title: 'Figures', read_only: false, learning_date: '2026-11-30', today_seconds: 45, active_seconds: 200, due_date: '2026-12-01', stage: 'retest' };

test('school day board totals use unique plans and keep zero-minute eligible people', () => {
  const next = { ...row, plan_id: 'new', today_seconds: 20, learning_date: '2026-12-01', stage: 'first' as const };
  const rows = [row, { ...row }, next];
  assert.deepEqual(learnerTimes(rows, [{id: 22, name: 'Unscheduled'}]), [
    {id: 22, name: 'Unscheduled', seconds: 0}, {id: 21, name: 'Learner', seconds: 65},
  ]);
  assert.deepEqual(followUpPlans(rows, '2026-12-01').map(value => value.plan_id), ['old']);
  assert.equal(studyTime(0), '尚无有效时长');
  assert.equal(studyTime(65), '1 分钟 5 秒');
});
test('full initial marks wait for the formal field decision in daily statistics', () => {
  const task = { id: 'daily:old', assignmentId: 'parent', dailyPlanId: 'old', learningDate: '2026-11-30',
    dailyStatus: 'completed', practiceVersion: 'v1', staffId: 21, attempts: [{total: 1, correct: 1}] } as LearningAssignment;
  const stages = new Map([['old', 'onsite' as const]]);
  assert.equal(learningStats([task], task.learningDate!, [21], stages).completed, 0);
  assert.deepEqual(selectDailyTasks([task], task.learningDate!, 'coach', stages), [task]);
  assert.equal(learningStats([task], task.learningDate!, [21], new Map([['old', 'complete']])).completed, 1);
});
test('schedule requests replay per employee across reloads and change with the assignment', async () => {
  const body = { staff_id: 21, course_id: 'figures', course_version: 'v1', learning_date: '2026-12-01', due_time: '23:59' };
  const key = await scheduleRequestId(actor, body);
  assert.equal(await scheduleRequestId({...actor}, {...body}), key);
  assert.notEqual(await scheduleRequestId(actor, {...body, staff_id: 22}), key);
  assert.notEqual(await scheduleRequestId({...actor, storeId: 3}, body), key);
  assert.notEqual(await scheduleRequestId(actor, {...body, due_time: '22:00'}), key);
});
test('sessions count foreground periods only and sequence stop before resume', async () => {
  const events: ActivityEvent[] = [];
  let ids = 0;
  const clock = activityClock(async event => { events.push(event); }, () => {}, () => 'session' + ++ids);
  clock.pulse(0);
  clock.engage(10);
  await clock.settled();
  clock.pulse(15_010);
  await clock.settled();
  clock.engage(16_000);
  clock.pulse(16_000 + idlePeriod);
  clock.stop();
  clock.engage(90_000);
  await clock.settled();
  clock.stop();
  await clock.settled();
  assert.deepEqual(events.map(e => [e.session_id, e.sequence, e.kind]), [
    ['session1', 1, 'start'], ['session1', 2, 'pulse'], ['session1', 3, 'stop'], ['session2', 1, 'start'], ['session2', 2, 'stop'],
  ]);
});
test('an expired activity session waits for fresh interaction and receives a new id', async () => {
  const events: ActivityEvent[] = [];
  const warnings: boolean[] = [];
  let ids = 0;
  const clock = activityClock(async event => {
    events.push(event);
    if (event.kind === 'pulse') throw new Error('expired');
  }, value => warnings.push(value), () => 'session' + ++ids);
  clock.engage(0);await clock.settled();
  clock.pulse(15_000);await clock.settled();
  clock.pulse(30_000);await clock.settled();
  clock.engage(31_000);await clock.settled();
  assert.deepEqual(events.map(e => [e.session_id, e.kind]), [['session1','start'],['session1','pulse'],['session2','start']]);
  assert.deepEqual(warnings, [false, true, false]);
});
test('late acknowledgements cannot turn background waiting into a credited stop', async () => {
  const events: ActivityEvent[] = [];
  let release!: () => void;
  let observed = 0;
  const clock = activityClock(async event => {
    events.push(event);
    if (event.kind === 'start') await new Promise<void>(resolve => { release = resolve; });
  }, () => {}, () => 'delayed', () => observed);
  clock.engage(0);
  await Promise.resolve();
  observed = 500;
  clock.stop();
  observed = 15_000;
  release();
  await clock.settled();
  assert.deepEqual(events.map(event => event.kind), ['start']);
});
