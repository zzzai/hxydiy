import type { LearningAssignment, LearningCourse } from './learningModel';
export type DailyFilter = 'pending' | 'coach' | 'retry' | 'overdue' | 'all';
export const latestAttempt=(item:LearningAssignment)=>item.attempts.slice(-1)[0];
export function shanghaiDay(value: string | number = Date.now()){return new Date(new Date(value).getTime()+8*60*60*1000).toISOString().slice(0,10);}
export function isComplete(item:LearningAssignment){if(item.dailyStatus)return item.dailyStatus==='completed';const latest=latestAttempt(item);return !!latest && latest.total>0 && latest.correct===latest.total;}
export function priority(item:LearningAssignment){const latest=latestAttempt(item);return item.dailyStatus==='needs_retry'?0:latest&&!isComplete(item)?1:item.sectionsRead.length&&!isComplete(item)?2:!isComplete(item)?3:4;}
export function orderedLessons(items:LearningAssignment[],courses:LearningCourse[]){return items.filter(item=>courses.some(c=>c.id===item.courseId&&c.version===item.courseVersion)).slice().sort((a,b)=>priority(a)-priority(b)||a.assignedAt.localeCompare(b.assignedAt)||courses.findIndex(c=>c.id===a.courseId)-courses.findIndex(c=>c.id===b.courseId)||a.id.localeCompare(b.id));}
export function progressLabel(item:LearningAssignment){
 if(item.dailyStatus){const label={scheduled:'尚未到学习日期',not_started:'未开始',in_progress:'学习中',ready:'待答题',needs_coaching:'有错题 · 待辅导',needs_retry:'已辅导 · 待复练',completed:'已完成'}[item.dailyStatus];return label+(item.overdue?' · 已逾期':item.completedLate?' · 补学完成':'');}
 const last=latestAttempt(item);return last ? isComplete(item)?'练习全对':String(last.total-last.correct)+' 道错题待复习' : item.sectionsRead.length?'继续学习':'还没开始';
}
export function needsCoaching(item:LearningAssignment){if(item.dailyStatus)return item.dailyStatus==='needs_coaching';return !!latestAttempt(item)&&!isComplete(item);}
type Stages = ReadonlyMap<string, import('./learningCycleModel').CycleStage>;
export function completedPlan(item: LearningAssignment, stages?: Stages) {
  return item.practiceVersion ? stages?.get(item.dailyPlanId!) === 'complete' : isComplete(item);
}
export function selectDailyTasks(items:LearningAssignment[],day:string,filter:DailyFilter,stages?:Stages){
 return items.filter(item=>{
   if (!item.dailyPlanId) return false;
   const stage = item.practiceVersion && stages?.get(item.dailyPlanId);
   if (filter === 'overdue') return !!item.overdue && !completedPlan(item, stages) && (!item.practiceVersion || !item.attempts.length);
   if (item.learningDate !== day) return false;
   if (filter === 'all') return true;
   if (filter === 'pending') return !completedPlan(item, stages);
   if (filter === 'coach') return item.practiceVersion ? stage === 'onsite' : needsCoaching(item);
   return item.practiceVersion ? stage === 'practice' || stage === 'retest' || stage === 'recommend' : item.dailyStatus === 'needs_retry';
 });
}
export function learningStats(items:LearningAssignment[],day:string,rosterIds:number[],stages?:Stages){
 const daily=selectDailyTasks(items,day,'all',stages);
 const completed = daily.filter(item => completedPlan(item,stages)).length;
 return {assigned:daily.length,completed,incomplete:daily.length-completed,
 coaching:selectDailyTasks(daily,day,'coach',stages).length,retry:selectDailyTasks(daily,day,'retry',stages).length,
 unassigned:rosterIds.filter(id=>!daily.some(i=>i.staffId===id)).length};
}

export function learningQueue(
 actor: { id: number; storeId: number }, tasks: LearningAssignment[], courses: LearningCourse[],
 today: string, stages: Stages,
) {
 const own = tasks.filter(item => item.staffId === actor.id && item.storeId === actor.storeId &&
   !item.readOnly && item.dailyPlanId && item.learningDate && item.learningDate <= today && item.dailyStatus !== 'scheduled');
 const active = own.filter(item => item.learningDate === today || item.overdue);
 const scheduled = active.filter(item => item.learningDate === today);
 const completed = scheduled.filter(item => completedPlan(item, stages)).length;
 const available = orderedLessons(own, courses);
 const pending = available.filter(item => active.includes(item) && !completedPlan(item, stages) &&
   (!item.practiceVersion || (!item.attempts.length && (!stages.has(item.dailyPlanId!) || stages.get(item.dailyPlanId!) === 'first'))));
 const next = pending.find(item => !needsCoaching(item)) ?? pending[0];
 const unresolved = active.some(item => !completedPlan(item, stages) &&
   (!available.includes(item) || (item.practiceVersion && !pending.includes(item) &&
     !['recommend', 'practice', 'retest', 'onsite', 'waiting'].includes(stages.get(item.dailyPlanId!) ?? ''))));
 return { next, available, unresolved, completed, assigned: scheduled.length };
}
