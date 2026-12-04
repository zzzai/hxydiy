import { useEffect, useRef, useState } from 'react';
import { client, getStaff } from '../../api';
import { requestErrorMessage } from '../../requestError';
import './personal-training.css';

type Observation = { kind: string; detail: string; observed_on: string };
type Goal = {
  id: string; staff_id: number; action: string; status: string; assignment_id: string;
  daily_plan_id: string; course_title: string; observed_on: string; context: string;
  strength: string; source_name: string; check_action: string; notification: string;
  notice_id: string | null; knowledge_status: string; practice_status: string;
  active_here: boolean; observations: Observation[];
};
type Course = { id: string; version: string; title: string };
type Bootstrap = {
  roster: Array<{ id: number; name: string }>;
  courses: Course[];
  assignableCourses: Array<{ id: string; version: string }>;
};
type Props = { focusGoal?: string; deliveryId?: string; onOpenLearning?: (assignmentId: string, dailyPlanId: string) => void };
type Result = { outcome: string; observation_id: string; message?: string };
const today = () => new Date().toLocaleDateString('sv-SE', { timeZone: 'Asia/Shanghai' });
const labels: Record<string, string> = {
  pending: '待发送', sending: '发送中', accepted: '企微已受理', rejected: '发送未受理',
  unknown: '结果待核查', blocked: '需核对账号', cancelled: '已停止',
};

export default function PersonalTrainingPanel({ focusGoal, deliveryId, onOpenLearning }: Props) {
  const staff = getStaff();
  const identity = `${staff?.id}:${staff?.store_id}:${staff?.role}`;
  const manager = staff?.role === 'manager';
  const [goals, setGoals] = useState<Goal[]>([]);
  const [bootstrap, setBootstrap] = useState<Bootstrap>();
  const [error, setError] = useState('');
  const [message, setMessage] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [person, setPerson] = useState('');
  const [context, setContext] = useState('');
  const [strength, setStrength] = useState('');
  const [action, setAction] = useState('');
  const [observedOn, setObservedOn] = useState(today());
  const [observation, setObservation] = useState('');
  const [course, setCourse] = useState('');
  const [learningDate, setLearningDate] = useState(today());
  const [deadline, setDeadline] = useState('21:00');
  const [signal, setSignal] = useState('confirm_after_adjustment');
  const [cancelReasons, setCancelReasons] = useState<Record<string, string>>({});
  const [details, setDetails] = useState<Record<string, string>>({});
  const keys = useRef<Record<string, string>>({});
  const pending = useRef(false);
  const current = useRef(identity);
  current.current = identity;
  const key = (name: string) => keys.current[name] ?? (keys.current[name] = crypto.randomUUID());
  const edited = (name: string) => { delete keys.current[name]; };

  const read = async () => {
    const [goalResult, learningResult] = await Promise.all([
      client.get<{ goals: Goal[] }>('/personal-training/goals'),
      client.get<Bootstrap>('/staff-learning/bootstrap'),
    ]);
    if (current.current !== identity) return;
    setGoals(goalResult.data.goals);
    setBootstrap(learningResult.data);
  };
  useEffect(() => {
    let active = true;
    setError(''); setLoading(true);
    void read().catch((failure) => { if (active) setError(requestErrorMessage(failure)); })
      .finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [identity]);
  useEffect(() => {
    if (!deliveryId) return;
    void client.post<{ assignment_id: string; daily_plan_id: string }>(
      `/personal-training/notices/${encodeURIComponent(deliveryId)}/open`,
    ).then(({ data }) => {
      if (current.current === identity) onOpenLearning?.(data.assignment_id, data.daily_plan_id);
    }).catch((failure) => setError(requestErrorMessage(failure)));
  }, [deliveryId, identity]);

  const run = async (task: () => Promise<void>) => {
    if (pending.current) return;
    pending.current = true; setBusy(true); setError(''); setMessage('');
    try {
      await task();
      if (current.current === identity) await read();
    } catch (failure) {
      if (current.current === identity) setError(requestErrorMessage(failure));
    } finally {
      pending.current = false;
      if (current.current === identity) setBusy(false);
    }
  };
  const goalRef = useRef<HTMLElement>(null);
  useEffect(() => { if (!loading && focusGoal) goalRef.current?.scrollIntoView({block: 'start'}); }, [focusGoal, loading]);
  const clearObservation = () => { setContext(''); setStrength(''); setAction(''); };
  const observe = () => run(async () => {
    const { data } = await client.post<Result>('/personal-training/automatic', {
      request_id: key('observation'), staff_id: Number(person), observed_on: observedOn,
      context, strength, action, signal, learning_date: learningDate, due_time: deadline,
    });
    if (data.outcome === 'manual_required') {
      setObservation(data.observation_id);
      setMessage(data.message || '观察已保存，请手动选择本店课程。');
    } else if (data.outcome === 'existing_plan') {
      setMessage(data.message || '当天已有学习安排，请先查看原任务。');
    } else {
      setMessage(data.outcome === 'existing_goal' ? '已有训练安排，观察已保存。' : '观察已保存，学习安排已生成。');
      clearObservation();
    }
    delete keys.current.observation;
  });
  const recommend = () => run(async () => {
    const { data } = await client.post<{ suggestion: null | { course_id: string; course_version: string }; reason?: string }>(
      `/personal-training/observations/${observation}/suggest`, { signal },
    );
    if (!data.suggestion) { setMessage(data.reason || '暂未找到匹配课程，请手动选择。'); return; }
    setCourse(JSON.stringify([data.suggestion.course_id, data.suggestion.course_version]));
    setMessage('已选出建议课程，请核对后安排。');
  });
  const arrange = () => run(async () => {
    const [course_id, course_version] = JSON.parse(course) as [string, string];
    await client.post('/personal-training/goals', {
      request_id: key('goal'), observation_id: observation, course_id, course_version,
      learning_date: learningDate, due_time: deadline,
    });
    delete keys.current.goal; setObservation(''); clearObservation();
    setMessage('学习安排已保存。');
  });
  const add = (goal: Goal, kind: 'achieved' | 'continue' | 'clarification') => run(async () => {
    await client.post(`/personal-training/goals/${goal.id}/observations`, {
      request_id: key(goal.id + kind), kind, detail: details[goal.id] || '', observed_on: today(),
    });
    delete keys.current[goal.id + kind];
    setDetails((values) => ({ ...values, [goal.id]: '' }));
    setMessage('记录已保存。');
  });
  const courses = bootstrap?.courses.filter((item) =>
    bootstrap.assignableCourses.some((value) => value.id === item.id && value.version === item.version),
  ) || [];

  return <section className="personal-training" aria-label="个人训练">
    <header className="personal-training__header">
      <h1>{manager ? '团队个人训练' : '我的这次训练'}</h1>
      <p>{manager ? '从一次具体观察开始，帮助伙伴练好一个动作。' : '知道这次为什么练、练什么。'}</p>
    </header>
    {error && <p className="personal-training__alert" role="alert">{error}</p>}
    {message && <p className="personal-training__message" role="status">{message}</p>}
    {loading && <p role="status">正在读取训练安排…</p>}

    {manager && <details className="personal-training__form-card">
      <summary>记录观察，安排学习</summary>
      <fieldset disabled={busy} className="personal-training__fields">
        <label>技师<select value={person} onChange={(e) => { edited('observation'); setPerson(e.target.value); }}>
          <option value="">选择技师</option>
          {bootstrap?.roster.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
        </select></label>
        <label>观察日期<input type="date" value={observedOn} onChange={(e) => { edited('observation'); setObservedOn(e.target.value); }} /></label>
        <label>当时的场景<input value={context} placeholder="例如：服务中顾客提出调整" onChange={(e) => { edited('observation'); setContext(e.target.value); }} /></label>
        <label>做得好的动作（选填）<input value={strength} placeholder="例如：听到后及时调整" onChange={(e) => { edited('observation'); setStrength(e.target.value); }} /></label>
        <label>接下来练什么动作<textarea value={action} placeholder="写下能看见、能练习的具体动作" onChange={(e) => { edited('observation'); setAction(e.target.value); }} /></label>
        <label>希望加强的方向<select value={signal} onChange={(e) => { edited('observation'); setSignal(e.target.value); }}>
          <option value="confirm_after_adjustment">调整后确认感受</option><option value="quiet_service">减少打扰</option><option value="explain_price">讲清费用</option>
        </select></label>
        <div className="personal-training__dates">
          <label>学习日期<input type="date" value={learningDate} onChange={(e) => { edited('observation'); edited('goal'); setLearningDate(e.target.value); }} /></label>
          <label>截止时间<input type="time" value={deadline} onChange={(e) => { edited('observation'); edited('goal'); setDeadline(e.target.value); }} /></label>
        </div>
        <button className="personal-training__primary" disabled={!person || action.trim().length < 8 || context.trim().length < 2 || !!observation} onClick={observe}>
          {busy ? '正在保存…' : '保存观察并安排学习'}
        </button>
        {observation && <div className="personal-training__fallback">
          <p>观察已保存。自动推荐暂未完成，可手动选择课程。</p>
          <button type="button" className="personal-training__secondary" onClick={recommend}>重新推荐课程</button>
          <label>本店课程<select value={course} onChange={(e) => { edited('goal'); setCourse(e.target.value); }}>
            <option value="">选择课程</option>
            {courses.map((item) => <option key={`${item.id}:${item.version}`} value={JSON.stringify([item.id, item.version])}>{item.title}</option>)}
          </select></label>
          <button className="personal-training__primary" disabled={!course} onClick={arrange}>安排学习</button>
        </div>}
      </fieldset>
    </details>}

    {!loading && goals.length === 0 && <div className="personal-training__empty">暂时没有个人训练安排</div>}
    {goals.map((goal) => <article className="personal-training__goal" key={goal.id} ref={goal.id === focusGoal ? goalRef : undefined}>
      <div className="personal-training__goal-head">
        <span>{manager ? bootstrap?.roster.find((item) => item.id === goal.staff_id)?.name || '原门店伙伴' : '本次训练'}</span>
        <span>{goal.status === 'active' ? '进行中' : goal.status === 'complete' ? '已完成' : '已结束'}</span>
      </div>
      <h2>{goal.course_title}</h2>
      <div className="personal-training__focus"><small>这次练习</small><p>{goal.action}</p></div>
      <dl className="personal-training__facts">
        <div><dt>观察依据</dt><dd>{goal.observed_on}{goal.source_name ? ` · ${goal.source_name}` : ''} · {goal.context}</dd></div>
        {goal.strength && <div><dt>继续保持</dt><dd>{goal.strength}</dd></div>}
        {goal.check_action && <div><dt>下次现场检查</dt><dd>{goal.check_action}</dd></div>}
      </dl>
      <div className="personal-training__status">
        <span>知识：{goal.knowledge_status === 'completed' ? '练习已完成' : '尚未完成'}</span>
        <span>现场：{goal.practice_status === 'achieved' ? '已观察到做到' : goal.practice_status === 'continue' ? '继续练' : '尚未观察'}</span>
      </div>
      {!goal.active_here && <p className="personal-training__alert">技师不在本店，请由店长处理原训练。</p>}
      {manager && <p className="personal-training__muted">提醒：{labels[goal.notification] || '暂不可用'}</p>}
      {manager && goal.notice_id && ['blocked', 'rejected'].includes(goal.notification) && <button className="personal-training__secondary" disabled={busy} onClick={() => run(async () => {
        await client.post(`/personal-training/notices/${goal.notice_id}/resume`); setMessage('提醒已重新安排。');
      })}>重新安排提醒</button>}
      {goal.observations.length > 0 && <div className="personal-training__history">
        {goal.observations.map((item, index) => <p key={index}>{item.observed_on} · {item.kind === 'achieved' ? '现场已做到' : item.kind === 'continue' ? '继续练' : item.kind === 'closed' ? '店长结束安排' : item.kind === 'initial' ? '店长新观察' : '本人补充'}：{item.detail}</p>)}
      </div>}
      {onOpenLearning && <button className="personal-training__primary" onClick={() => onOpenLearning(goal.assignment_id, goal.daily_plan_id)}>查看学习</button>}
      {goal.status === 'active' && goal.active_here && <div className="personal-training__followup">
        <label>{manager ? '现场观察事实' : '补充当时情况'}<textarea value={details[goal.id] || ''} onChange={(e) => {
          edited(goal.id + 'achieved'); edited(goal.id + 'continue'); edited(goal.id + 'clarification');
          setDetails((values) => ({ ...values, [goal.id]: e.target.value }));
        }} /></label>
        <div className="personal-training__actions">
          {manager ? <>
            <button className="personal-training__secondary" disabled={busy || (details[goal.id] || '').trim().length < 8} onClick={() => add(goal, 'achieved')}>现场已做到</button>
            <button className="personal-training__secondary" disabled={busy || (details[goal.id] || '').trim().length < 8} onClick={() => add(goal, 'continue')}>继续练</button>
          </> : <button className="personal-training__secondary" disabled={busy || (details[goal.id] || '').trim().length < 8} onClick={() => add(goal, 'clarification')}>保存补充</button>}
        </div>
      </div>}
      {manager && goal.status === 'active' && <details className="personal-training__finish">
        <summary>完成或结束训练</summary>
        <button className="personal-training__secondary" disabled={busy || !goal.active_here || goal.knowledge_status !== 'completed' || goal.practice_status !== 'achieved'} onClick={() => run(async () => {
          await client.post(`/personal-training/goals/${goal.id}/close`, { action: 'complete' }); setMessage('训练已完成。');
        })}>完成训练</button>
        <label>结束原因<input value={cancelReasons[goal.id] || ''} onChange={(e) => setCancelReasons((values) => ({ ...values, [goal.id]: e.target.value }))} /></label>
        <button className="personal-training__secondary" disabled={busy || (cancelReasons[goal.id] || '').trim().length < 4} onClick={() => run(async () => {
          await client.post(`/personal-training/goals/${goal.id}/close`, { action: 'cancel', reason: cancelReasons[goal.id] }); setMessage('训练安排已结束。');
        })}>结束此安排</button>
      </details>}
    </article>)}
  </section>;
}
