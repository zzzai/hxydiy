import { actionLabels, cycleHint, type MeetingWork } from './meetingWork';
import { followUpPlans, type BoardRow } from './learning/learningCycleModel';
import type { InspectionStatus } from './inspectionAgenda';
import type { Supply } from './ManagerSupplyShelf';
import { displayTime, type Followup } from './memberFollowups';

export type TodaySnapshot = {
  staff_id: number; store_id: number; store_name?: string; business_date: string; as_of: string;
  areas: { key: string; label: string }[];
  checklist?: { key: string; label: string; group: 'public' | 'spa'; photographed: boolean }[];
  issues: { id: number; area: string; label: string; status: InspectionStatus; image_url?: string; location: string; evidence: string; action: string }[];
  followups_available: boolean; followups: Followup[];
};
export type TeamMember = {
  staff_id: number; name: string; complete: boolean; overdue: boolean;
  learning?: { title: string }; assessment?: { course_name: string; result: string; hq_status: string };
};
export type Goal = {
  id: string; staff_id: number; action: string; course_title: string; active_here: boolean;
  knowledge_status: string; practice_status: string; status: string;
};
export type Task = {
  id: string; group: '人' | '货' | '场'; subject: string; business: string; reason: string; action: string;
  target: 'followup' | 'area' | 'issue' | 'tech' | 'goal' | 'delivery' | 'cycle' | 'stock'; ref: string; rank: number; later?: boolean;
};
export function managerAgenda(snapshot: TodaySnapshot | null, team: TeamMember[], goals: Goal[], supply: Supply | null, board: BoardRow[] = [], links: MeetingWork[] = []): Task[] {
  const tasks: Task[] = [];
  for (const item of snapshot?.followups ?? []) {
    const due = item.due_at && Date.parse(item.due_at) <= Date.parse(snapshot!.as_of);
    const active = item.status === 'pending' || item.status === 'awaiting_reply';
    if (!item.available || !active) continue;
    tasks.push({ id: 'followup-' + item.id, group: '人', subject: item.member_label, business: '会员服务约定',
      reason: [item.last_contact_result === 'not_reached' && '上次未联系上', item.due_at && ((item.last_contact_result === 'not_reached' ? '跟进提醒 ' : '约定 ') + displayTime(item.due_at)), item.reason, '负责人 ' + item.owner_label].filter(Boolean).join(' · '),
      action: item.owned ? '查看并跟进' : '查看约定', target: 'followup', ref: item.id,
      rank: due && item.owned ? 1 : 6, later: !due || !item.owned });
  }
  for (const issue of snapshot?.issues ?? []) {
    const reviewing = issue.status === 'reviewing';
    const unread = issue.status === 'unreviewed';
    tasks.push({ id: 'issue-' + issue.id, group: '场', subject: issue.label,
      business: unread ? '巡检审核未完成' : reviewing ? '巡检待复查' : issue.status === 'fix' ? '巡检整改' : '巡检补拍',
      reason: [issue.location, issue.evidence, issue.action].filter(Boolean).join(' · '),
      action: unread ? '查看审核记录' : reviewing ? '查看复查进度' : '查看原图与复拍', target: 'issue', ref: String(issue.id),
      rank: issue.status === 'fix' ? 2 : 3, later: reviewing || unread });
  }
  if (supply?.available && !supply.stale) {
    for (const order of supply.orders) {
      if (!['SHIPPED', 'PARTIALLY_SHIPPED'].includes(order.status)) continue;
      tasks.push({ id: 'delivery-' + order.number, group: '货', subject: order.number, business: '核对到货',
        reason: '供货单记录' + (order.status === 'SHIPPED' ? '已发货' : '部分发货') + ' · ' + supply.as_of,
        action: '核对供货单', target: 'delivery', ref: order.number, rank: 3 });
    }
  }
  for (const goal of goals) {
    if (goal.status !== 'active' || !goal.active_here || goal.knowledge_status !== 'completed' || goal.practice_status === 'achieved') continue;
    const person = team.find(row => row.staff_id === goal.staff_id);
    tasks.push({ id: 'goal-' + goal.id, group: '人', subject: person?.name || goal.course_title, business: '技师现场复评',
      reason: goal.course_title + ' · ' + goal.action, action: '记录现场观察', target: 'goal', ref: goal.id, rank: 4 });
  }
  for (const tech of team) {
    const returned = tech.assessment?.hq_status === 'returned' || tech.assessment?.result === 'failed';
    if (!returned && !(tech.learning && tech.overdue && !tech.complete)) continue;
    tasks.push({ id: 'tech-' + tech.staff_id, group: '人', subject: tech.name, business: returned ? '技师复训' : '学习逾期',
      reason: (returned ? tech.assessment?.course_name : tech.learning?.title) || '查看学习与考核记录',
      action: '查看学习与考核', target: 'tech', ref: String(tech.staff_id), rank: 4 });
  }
  for (const row of followUpPlans(board, snapshot?.business_date || '')) {
    const onsite = row.stage === 'onsite';
    tasks.push({id:'cycle-' + row.plan_id, group:'人', target:'cycle', ref:row.plan_id, rank:4, later:!onsite,
      subject:row.staff_name + ' · ' + row.title, business:actionLabels[row.stage], reason:cycleHint(row),
      action:onsite ? '去复评' : '查看复练安排'});
  }
  for (const link of links) {
    if (link.kind !== 'stock' || link.done || link.state !== 'count' || tasks.some(task => task.id === 'stock-' + link.ref)) continue;
    tasks.push({id:'stock-' + link.ref, group:'货', target:'stock', ref:link.ref, rank:3,
      subject:link.title, business:'会议事项', reason:link.day + ' 会议安排，按货品核对实物数量。', action:'去盘点'});
  }
  for (const area of snapshot?.areas ?? []) tasks.push({ id: 'area-' + area.key, group: '场', subject: area.label,
    business: '区域巡检', reason: '当日清单尚无该区域的现场照片', action: '前往拍摄点', target: 'area', ref: area.key, rank: 5 });
  return tasks.sort((a, b) => Number(!!a.later) - Number(!!b.later) || a.rank - b.rank);
}
