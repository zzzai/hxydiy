import type { BoardRow } from './learning/learningCycleModel';

export type Source = 'cycle' | 'issue' | 'stock';
export type MeetingChoice = {
  kind: Source; ref: string; title: string; subject?: string; detail: string; state: string; done: boolean;
};
export type MeetingWork = MeetingChoice & { capture_id: string; day: string };
export type WorkResponse = {staff_id: number; store_id: number; items: MeetingWork[]; choices: MeetingChoice[]};
export const actionLabels: Record<string, string> = {
  fix:'待整改', retake:'待补拍', reviewing:'复查中', unreviewed:'待审核', closed:'复查通过',
  practice:'待复练', recommend:'待领练习', retest:'待复测', waiting:'等隔日复测', onsite:'待复评',
  complete:'已掌握', count:'待盘点', counted:'已实盘', unavailable:'原记录暂不可用',
};
export const lessonPath = (id: string) => '/store/learning?lesson=' + encodeURIComponent('daily:' + id);
export function cycleHint(row: BoardRow) {
  if (row.stage === 'onsite') return '隔日复测已通过，请现场观察一次。';
  if (row.stage === 'waiting') return row.due_date ? row.due_date + ' 换图复测' : '等待隔日换图复测';
  if (row.stage === 'retest') return '已到复测日，等技师完成换图复测。';
  if (row.stage === 'complete') return '现场复评通过';
  return row.stage === 'recommend' ? '等技师进入课程领取练习。' : '等技师完成针对性练习。';
}
export function mentions(choice: MeetingChoice, transcript: string) {
  const action = {issue: /整改|清理|复拍|补拍|复查/, cycle: /带教|复练|复评|复测|再练/, stock: /实盘|盘点|清点/};
  return !!choice.subject && transcript.split(/[。！？\n]/).some(line =>
    line.includes(choice.subject!) && action[choice.kind].test(line));
}
