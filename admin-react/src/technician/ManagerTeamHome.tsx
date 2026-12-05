import { useEffect, useState } from 'react';
import { CheckCircleOutlined, RightOutlined, TeamOutlined } from '@ant-design/icons';
import { client } from '../api';
import { useTechnicianSession } from './useTechnicianSession';
import { cycleLabels, studyTime, type BoardRow } from './learning/learningCycleModel';
import { completedPlan, progressLabel } from './learning/dailyLearningModel';
import type { LearningActor, LearningAssignment, LearningCourse } from './learning/learningModel';
import type { Goal } from './managerAgenda';

type Snapshot = { actor: LearningActor; learningToday: string; dailyTasks?: LearningAssignment[]; assignments: LearningAssignment[];
  courses: LearningCourse[] };
type Day = { items: LearningAssignment[]; courses: LearningCourse[]; date: string; board: Map<string, BoardRow> };
type Props = { staffId: number; storeId: number; enabled: boolean; training: boolean; goals: Goal[];
  open: (path: string) => void; weekly: () => void };
export default function ManagerTeamHome({ staffId, storeId, enabled, training, goals, open, weekly }: Props) {
  const [data, setData] = useState<Day>();
  const [error, setError] = useState(false);
  const [revision, setRevision] = useState(0);
  const [onlyIncomplete, filter] = useState(false);
  const current = useTechnicianSession();
  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const options = {signal: controller.signal};
    setData(undefined); setError(false);
    Promise.all([client.get<Snapshot>('/staff-learning/bootstrap', options),
      client.get<{rows: BoardRow[]}>('/staff-learning/progress-board', options)])
      .then(([snapshot, progress]) => {
        const { actor, learningToday, dailyTasks, assignments, courses } = snapshot.data;
        if (actor.role !== 'manager' || actor.storeId !== storeId || actor.id !== staffId || !learningToday) throw new Error('Learning scope mismatch');
        const items = (dailyTasks ?? assignments).filter(row => row.storeId === storeId && !!row.dailyPlanId);
        if (current() && !controller.signal.aborted) setData({items, date: learningToday, courses,
          board: new Map(progress.data.rows.map(row => [row.plan_id, row]))});
      }).catch(() => { if (current() && !controller.signal.aborted) setError(true); });
    return () => controller.abort();
  }, [staffId, storeId, enabled, current, revision]);
  const title = (item: LearningAssignment) => data?.courses.find(course => course.id === item.courseId && course.version === item.courseVersion)?.title || '已安排课程';
  const learning = (item?: LearningAssignment) => open('/store/learning' + (item ? '?lesson=' + encodeURIComponent(item.id) : ''));
  const stageMap = new Map([...data?.board ?? []].map(([id, row]) => [id, row.stage]));
  const today = data?.items.filter(item => item.learningDate === data.date) ?? [];
  const selected = onlyIncomplete ? today.filter(item => !completedPlan(item, stageMap)) : today;
  const onsite = data?.items.find(item => { const row = data.board.get(item.dailyPlanId!);
    return row?.stage === 'onsite' && !row.read_only && !item.readOnly && item.learningDate! <= data.date; });
  const goal = training ? goals.find(item => item.active_here && item.status === 'active' && item.knowledge_status === 'completed' && item.practice_status !== 'achieved') : undefined;
  const people = new Set(today.map(row => row.staffId));
  const incomplete = new Set(today.filter(row => !completedPlan(row, stageMap)).map(row => row.staffId));
  const ready = !!(onsite || goal);
  return <div className="jade-page"><header className="jade-title"><h1>技师</h1></header>
    <section className="jade-coach"><span className="jade-kicker">{ready ? <TeamOutlined aria-hidden="true" /> : <CheckCircleOutlined aria-hidden="true" />}现场复评</span>
      <h2>{onsite ? title(onsite) : goal?.course_title || (!enabled ? '本店带教' : error ? '复评进度暂未加载' : data ? '今天没有待复评' : '正在读取复评安排…')}</h2>
      {onsite ? <><p>{onsite.staffName} 已完成复测，等待店长现场观察。</p><ol className="jade-steps"><li>首次答题</li><li>隔日复测</li><li>现场复评</li></ol>
        <button className="jade-primary" onClick={() => learning(onsite)}>开始现场复评 <RightOutlined aria-hidden="true" /></button></>
        : goal ? <><p>{goal.action}</p><button className="jade-primary" onClick={() => open('/store/training?goal=' + encodeURIComponent(goal.id))}>查看复评目标 <RightOutlined aria-hidden="true" /></button></>
        : training && <button className="jade-link" onClick={() => open('/store/training')}>查看训练计划 <RightOutlined aria-hidden="true" /></button>}</section>
    <div className="jade-section-head"><h2>今日学习</h2>{data && <button className="jade-link" aria-pressed={onlyIncomplete} onClick={() => filter(!onlyIncomplete)}>{onlyIncomplete ? '显示全部' : '只看未完成'}</button>}</div>
    <section className="jade-paper">{!enabled ? <p className="jade-note">本店尚未开放正式日课。</p> : error ? <p className="jade-note" role="alert">学习进度未加载 <button className="jade-link" onClick={() => setRevision(n => n + 1)}>重新读取</button></p>
      : !data ? <p className="jade-note" role="status">正在读取本店日课…</p> : <>
        <div className="jade-caption"><span>{people.size ? (people.size - incomplete.size) + ' / ' + people.size + ' 人完成日课' : '今日尚未排课'}</span><span>{data.date}</span></div>
        {selected.map(item => { const row = data.board.get(item.dailyPlanId!); return <button key={item.id} className="jade-row" onClick={() => learning(item)}>
          <span><strong>{item.staffName}</strong><small>{title(item)} · {item.practiceVersion && row ? cycleLabels[row.stage] : progressLabel(item)}</small></span>
          <span className="jade-row-end">{row && row.today_seconds > 0 && <small>{studyTime(row.today_seconds)}</small>}<RightOutlined aria-hidden="true" /></span></button>; })}
        {today.length > 0 && selected.length === 0 && <p className="jade-note">今天已安排的日课都已完成。</p>}</>}</section>
    <div className="jade-actions">{enabled && <button onClick={() => learning()}>每日安排与错题</button>}
      {training && <button onClick={() => open('/store/training')}>记带教观察</button>}</div>
    <button className="jade-row jade-paper" onClick={weekly}><span>本周学习与考核</span><RightOutlined aria-hidden="true" /></button>
  </div>;
}
