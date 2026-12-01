import type { LearningActor } from './learningModel';

export type CycleStage = 'first' | 'recommend' | 'practice' | 'waiting' | 'retest' | 'onsite' | 'complete' | 'tracked_only';
type Score = { correct: number; total: number };
export type Drill = { id: string; title: string; instruction: string; prompt: string; choices: string[] };
export type RetestQuestion = { id: string; prompt: string; asset: string; alt: string; choices: string[] };
export type CycleProgress = {
  plan_id: string; staff_id: number; tracked: boolean; read_only: boolean; stage_token: string; active_seconds: number; stage: CycleStage;
  first: Score | null; last_drill: Score | null; last_retest: Score | null;
  due_date: string | null; recommendation_source: 'ai' | 'course' | null;
  drills: Drill[]; questions: RetestQuestion[]; observation: { passed: boolean; note: string } | null;
};
export type BoardRow = {
  plan_id: string; staff_id: number; staff_name: string; learning_date: string; title: string;
  stage: CycleStage; read_only: boolean; active_seconds: number; today_seconds: number; due_date: string | null;
};
export type CycleAction = {
  kind: 'recommend' | 'practice' | 'retest' | 'onsite'; request_id: string; expected_stage_token: string;
  answers?: Record<string, number>; passed?: boolean; note?: string;
};
export type CycleInput = Omit<CycleAction, 'request_id' | 'expected_stage_token'>;
export type ActivityEvent = { session_id: string; sequence: number; kind: 'start' | 'pulse' | 'stop' };
export type LearningCycleGateway = {
  board: (actor: LearningActor) => Promise<BoardRow[]>;
  progress: (actor: LearningActor, planId: string) => Promise<CycleProgress>;
  practice: (actor: LearningActor, planId: string, body: CycleAction) => Promise<CycleProgress>;
  activity: (actor: LearningActor, planId: string, event: ActivityEvent) => Promise<{ credited_seconds: number }>;
};

export const cycleLabels: Record<CycleStage, string> = {
  first: '待完成首次练习', recommend: '待准备错题练习', practice: '待做针对性练习', waiting: '等待隔日复测',
  retest: '待做变式图题', onsite: '待现场复评', complete: '已通过现场复评', tracked_only: '日常学习',
};

export function studyTime(seconds: number) {
  if (seconds <= 0) return '尚无有效时长';
  const minutes = Math.floor(seconds / 60);
  return minutes ? minutes + ' 分钟' + (seconds % 60 ? ' ' + seconds % 60 + ' 秒' : '') : seconds + ' 秒';
}

export async function scheduleRequestId(actor: LearningActor, body: { staff_id: number; course_id: string; course_version: string; learning_date: string; due_time: string }) {
  const fields = [actor.storeId, actor.id, actor.role, body.staff_id, body.course_id, body.course_version, body.learning_date, body.due_time];
  const digest = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(JSON.stringify(fields)));
  return 'daily-' + Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
}

export function uniquePlans(rows: BoardRow[]) {
  return Array.from(new Map(rows.map(row => [row.plan_id, row])).values());
}

export function learnerTimes(rows: BoardRow[], roster: Array<{ id: number; name: string }>) {
  const people = new Map(roster.map(person => [person.id, { ...person, seconds: 0 }]));
  for (const row of uniquePlans(rows)) {
    const person = people.get(row.staff_id) ?? { id: row.staff_id, name: row.staff_name, seconds: 0 };
    person.seconds += row.today_seconds;
    people.set(person.id, person);
  }
  return Array.from(people.values());
}

export function followUpPlans(rows: BoardRow[], today: string) {
  const order: Partial<Record<CycleStage, number>> = { retest: 0, practice: 1, recommend: 2, onsite: 3, waiting: 4 };
  return uniquePlans(rows).filter(row => !row.read_only && row.learning_date <= today && order[row.stage] !== undefined)
    .sort((a, b) => order[a.stage]! - order[b.stage]! || (a.due_date ?? a.learning_date).localeCompare(b.due_date ?? b.learning_date));
}
