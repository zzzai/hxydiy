import { useEffect, useMemo, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { client, getStaff } from '../../api';
import { requestErrorMessage } from '../../requestError';
import { LearningEntry } from './LearningPage';
import DailyLearningPage from './DailyLearningPage';
import DailyAutomationControl from './DailyAutomationControl';
import TodayLesson from './TodayLesson';
import type { LearningActor, LearningAssignment, LearningCourse, LearningGateway } from './learningModel';
import { shanghaiDay } from './dailyLearningModel';
import { scheduleRequestId, type BoardRow, type CycleProgress, type LearningCycleGateway } from './learningCycleModel';
import { learningIdentity } from './learningModel';

type Snapshot = { actor: LearningActor; assignments: LearningAssignment[]; dailyTasks?: LearningAssignment[]; learningToday?: string; courses: LearningCourse[]; roster: Array<{id:number;name:string}>; assignableCourses: Array<{id:string;version:string}> };
function tasks(data:Snapshot){return data.dailyTasks ?? data.assignments;}
function currentActor(): LearningActor | null {
  const staff = getStaff();
  return staff && typeof staff.id === 'number' && staff.id > 0 && staff.store_id && (staff.role === 'manager' || staff.role === 'technician') ? {id:staff.id,storeId:staff.store_id,role:staff.role as LearningActor['role'],name:staff.name || ''} : null;
}
function assertIdentity(expected: LearningActor) {
  const current = currentActor();
  if (!current || learningIdentity(current) !== learningIdentity(expected)) throw new Error('登录身份已变化，请重新进入学习');
}
function checkedSnapshot(data: Snapshot, expected: LearningActor): Snapshot {
  assertIdentity(expected);
  if (learningIdentity(data.actor) !== learningIdentity(expected)) throw new Error('学习身份不匹配，请重新登录');
  return data;
}
function learningError(failure: unknown): Error {
  const detail = (failure as {response?:{data?:{detail?:{code?:string}}}})?.response?.data?.detail;
  return Object.assign(new Error(requestErrorMessage(failure)), {code: detail?.code});
}
async function cycleRequest<T>(actor: LearningActor, action: () => Promise<{data: T}>): Promise<T> {
  assertIdentity(actor);
  try {
    const response = await action();
    assertIdentity(actor);
    return response.data;
  } catch (failure) {
    const detail = (failure as { response?: { data?: { detail?: { code?: string; message?: string } } } })?.response?.data?.detail;
    if (detail?.message && ['LEARNING_CYCLE_ANSWERS', 'LEARNING_CYCLE_STAGE', 'LEARNING_CYCLE_STALE', 'LEARNING_COURSE_UNAVAILABLE', 'LEARNING_OBSERVATION_REQUIRED'].includes(detail.code ?? '')) {
      throw Object.assign(new Error(detail.message), {code: detail.code});
    }
    throw learningError(failure);
  }
}
function checkedProgress(actor: LearningActor, planId: string, value: CycleProgress) {
  if (value.plan_id !== planId || !/^[a-f0-9]{64}$/.test(value.stage_token) || actor.role === 'technician' && value.staff_id !== actor.id) throw new Error('学习任务已变化，请重新读取');
  return value;
}
const cycleGateway: LearningCycleGateway = {
  board: async actor => (await cycleRequest(actor, () => client.get<{rows: BoardRow[]}>('/staff-learning/progress-board'))).rows,
  progress: async (actor, planId) => checkedProgress(actor, planId, await cycleRequest(actor,
    () => client.get<CycleProgress>('/staff-learning/plans/' + encodeURIComponent(planId) + '/progress'))),
  practice: async (actor, planId, body) => checkedProgress(actor, planId, await cycleRequest(actor,
    () => client.post<CycleProgress>('/staff-learning/plans/' + encodeURIComponent(planId) + '/practice', body))),
  activity: (actor, planId, body) => cycleRequest(actor, () =>
    client.post<{credited_seconds: number}>('/staff-learning/plans/' + encodeURIComponent(planId) + '/activity', body, {timeout: 10_000})),
};
type Batch = { signature: string; people: Array<{ id: number; name: string; done: boolean; error: string }> };
async function readSnapshot(expected: LearningActor, openToday = false): Promise<Snapshot> {
  assertIdentity(expected);
  try {
    const {data} = openToday && expected.role === 'technician'
      ? await client.post<Snapshot>('/staff-learning/today/open', {})
      : await client.get<Snapshot>('/staff-learning/bootstrap');
    return checkedSnapshot(data, expected);
  } catch (error) { throw new Error(requestErrorMessage(error)); }
}

export default function LearningLive({ entry = false, todayEntry = false, trainingEnabled = false }: {entry?:boolean; todayEntry?:boolean; trainingEnabled?:boolean}) {
  const navigate = useNavigate();
  const identity = currentActor();
  const identityKey = identity && learningIdentity(identity);
  const openOwnDay = !entry && trainingEnabled && identity?.role === 'technician';
  const [data,setData] = useState<Snapshot|null>(null);
  const [disabled,setDisabled] = useState(false);
  const [error,setError] = useState('');
  const [reload,setReload] = useState(0);
  const [assigning,setAssigning] = useState(false);
  const [learner,setLearner] = useState('');
  const [courseKey,setCourseKey] = useState('');
  const [busy,setBusy] = useState(false);
  const [report,setReport] = useState<{ total: number; done: number; errors: string[] } | null>(null);
  const [learningDate,setLearningDate] = useState(()=>shanghaiDay());
  const [today,setToday] = useState(()=>shanghaiDay());
  const [dueTime,setDueTime] = useState('23:59');
 const [ai,setAi] = useState({coach:false,plan:false});
  const saving = useRef(false);
  const pending = useRef<Batch>();
  function changedSchedule() { pending.current = undefined; setReport(null); setError(''); }
  const alive = useRef(true);
  useEffect(()=>{
    alive.current=true; let active=true;
    setData(null);setDisabled(false);setAi({coach:false,plan:false});
    changedSchedule();setAssigning(false);setLearner('');setCourseKey('');setBusy(false);saving.current=false;
    if (!identity) return;
    const expected=identity;
    void (async()=>{
      try {
        const status=await client.get<{enabled:boolean;ai_coach_enabled?:boolean;ai_plan_enabled?:boolean}>('/staff-learning/status');
        assertIdentity(expected);
        if (!active) return;
        if (!status.data.enabled) {setDisabled(true);return;}
        setAi({coach:!!status.data.ai_coach_enabled,plan:!!status.data.ai_plan_enabled});
        const snapshot=await readSnapshot(expected,openOwnDay);
        if(active){setData(snapshot);setLearningDate(snapshot.learningToday ?? shanghaiDay());setToday(snapshot.learningToday ?? shanghaiDay());}
      } catch(failure) {if(active)setError(requestErrorMessage(failure));}
    })();
    return ()=>{active=false;alive.current=false;};
  },[identityKey,reload,openOwnDay]);
  const gateway=useMemo<LearningGateway|null>(()=>!data ? null : {
    currentActor, cycle: trainingEnabled ? cycleGateway : undefined,
    list: async actor => {const snapshot=await readSnapshot(actor);if(alive.current){setToday(snapshot.learningToday ?? shanghaiDay());setData(previous=>{
      if(!previous||JSON.stringify(previous.roster)===JSON.stringify(snapshot.roster)&&JSON.stringify(previous.assignableCourses)===JSON.stringify(snapshot.assignableCourses)&&JSON.stringify(previous.courses)===JSON.stringify(snapshot.courses))return previous;
      return {...previous,roster:snapshot.roster,assignableCourses:snapshot.assignableCourses,courses:snapshot.courses};
    });}return tasks(snapshot);},
    execute: async(actor,command)=>{
      assertIdentity(actor);
      const body={kind:command.kind,request_id:command.requestId,expected_revision:command.expectedRevision,
        ...(command.dailyPlanId ? {daily_plan_id:command.dailyPlanId}:{}),
        ...(command.sectionId ? {section_id:command.sectionId}:{}),
        ...(command.answers ? {answers:command.answers}:{}),
        ...(command.note !== undefined ? {note:command.note}:{})};
      try {
        const response=await client.post<Snapshot>(`/staff-learning/assignments/${command.assignmentId}/actions`,body);
        const snapshot=checkedSnapshot(response.data, actor);if(alive.current)setToday(snapshot.learningToday ?? shanghaiDay());return tasks(snapshot);
      } catch(failure) {throw learningError(failure);}
    }
  },[data?.actor.id,data?.actor.storeId,data?.actor.role,trainingEnabled]);
  if (data && identityKey !== learningIdentity(data.actor)) return null;
  if (disabled) return entry || todayEntry ? null : <section className="learning-page"><button className="learning-back" onClick={()=>navigate(identity?.role==='manager'?'/store':'/today')}>返回工作台</button><p>学习任务暂未开放。</p></section>;
  if (error && !data) return <div className="learning-page" role="alert"><p>{error}</p><button className="dl-secondary" onClick={()=>setReload(value=>value+1)}>重新读取学习任务</button></div>;
  if (!data || !gateway) return entry ? null : <p className="learning-page" role="status">正在读取学习任务…</p>;
  if (todayEntry) return <TodayLesson actor={data.actor} tasks={tasks(data)} courses={data.courses} today={today} gateway={gateway}/>;
  if (entry) return <LearningEntry actor={data.actor} courses={data.courses} gateway={gateway}/>;
  const arrange=async(event:React.FormEvent)=>{
    event.preventDefault();
    if (saving.current || data.actor.role !== 'manager') return;
    const course = data.assignableCourses.find(c => JSON.stringify([c.id, c.version]) === courseKey);
    const eligible = data.roster.filter(person => learner === 'all' || String(person.id) === learner);
    if (!course || !eligible.length || !learningDate || !dueTime) return;
    const signature = JSON.stringify([identityKey, learner, courseKey, learningDate, dueTime]);
    if (pending.current?.signature !== signature) {
      pending.current = { signature, people: eligible.map(person => ({ ...person, done: false, error: '' })) };
    }
    const batch = pending.current;
    const active = () => alive.current && pending.current === batch && currentActor() && learningIdentity(currentActor()!) === identityKey;
    let latest: Snapshot | undefined;
    saving.current = true;setBusy(true);setError('');
    try {
      for (const person of batch.people.filter(person => !person.done)) {
        if (!active()) return;
        if (!eligible.some(candidate => candidate.id === person.id)) { person.error = '已不在可安排技师名单中'; continue; }
        try {
          const body = { staff_id: person.id, course_id: course.id, course_version: course.version, learning_date: learningDate, due_time: dueTime };
          const request_id = await scheduleRequestId(data.actor, body);
          if (!active()) return;
          const response = await client.post<Snapshot>('/staff-learning/assignments', { ...body, request_id });
          if (!active()) return;
          latest = checkedSnapshot(response.data, data.actor);
          person.done = true;person.error = '';
        } catch (failure) { if (active()) person.error = requestErrorMessage(failure); }
      }
      if (!active()) return;
      if (latest) setData(latest);
      setReport({ total: batch.people.length, done: batch.people.filter(person => person.done).length,
        errors: batch.people.filter(person => !person.done).map(person => person.name + ' · ' + person.error) });
    } finally { if (active()) {saving.current=false;setBusy(false);} }
  };
  const scheduleControls=<div className="dl-schedule-controls">
    <label htmlFor="learning-date">学习日期（北京时间）<input id="learning-date" type="date" required value={learningDate} disabled={busy} onChange={e=>{setLearningDate(e.target.value);changedSchedule();}}/></label>
    <label htmlFor="learning-due">当天截止<input id="learning-due" type="time" required value={dueTime} disabled={busy} onChange={e=>{setDueTime(e.target.value);changedSchedule();}}/></label>
  </div>;
  const arrangeForm=data.actor.role==='manager' && <>{trainingEnabled && <DailyAutomationControl actor={data.actor}/>}<section className="dl-arrange">
      <button className="dl-secondary" aria-expanded={assigning} onClick={()=>setAssigning(value=>!value)}>安排学习</button>
      {assigning && (data.roster.length ? <form onSubmit={arrange}>
        <label htmlFor="learning-person">安排给谁</label><select id="learning-person" value={learner} disabled={busy} onChange={event=>{setLearner(event.target.value);changedSchedule();}} required>
          <option value="">选择本店技师</option><option value="all">全部可安排技师（{data.roster.length} 人）</option>
          {data.roster.map(person=><option key={person.id} value={person.id}>{person.name}</option>)}</select>
        <label htmlFor="learning-course">课程</label><select id="learning-course" value={courseKey} disabled={busy} onChange={event=>{setCourseKey(event.target.value);changedSchedule();}} required>
          <option value="">选择课程</option>{data.assignableCourses.map(course=><option key={JSON.stringify([course.id,course.version])} value={JSON.stringify([course.id,course.version])}>
            {data.courses.find(value=>value.id===course.id&&value.version===course.version)?.title}</option>)}</select>
        <button className="dl-primary" disabled={busy || !learner || !courseKey || !!report && report.done === report.total}>
          {busy ? '正在安排…' : report?.errors.length ? '重试未安排的 ' + report.errors.length + ' 人' : learner === 'all' ? '确认安排给 ' + data.roster.length + ' 人' : '确认安排'}</button>
        {report && <div role="status"><p>已安排 {report.done}/{report.total} 人。</p>{report.errors.map(message=><p key={message}>{message}</p>)}</div>}
      </form> : <p className="dl-muted">本店暂无可安排的技师。请先核对在岗技师及其企微绑定，再刷新名单。</p>)}
    </section></>;
  return <DailyLearningPage key={identityKey+':'+tasks(data).map(a=>a.id).join(':')} actor={data.actor} courses={data.courses} gateway={gateway} arrange={arrangeForm} scheduleControls={scheduleControls} learningDate={learningDate} dueTime={dueTime} today={today} roster={data.roster} storeName={getStaff()?.store_name} aiCoachEnabled={ai.coach} aiPlanEnabled={ai.plan}/>;
}
