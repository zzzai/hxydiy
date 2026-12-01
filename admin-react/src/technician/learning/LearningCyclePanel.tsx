import { useEffect, useRef, useState } from 'react';
import { CycleQuiz, OnsiteObservation } from './LearningCycleForms';
import { cycleLabels, studyTime, type CycleInput, type CycleProgress } from './learningCycleModel';
import { learningIdentity, type LearningActor, type LearningGateway } from './learningModel';

type Props = { actor: LearningActor; gateway: LearningGateway; planId: string; readOnly: boolean; onReadOnly: (planId: string) => void; onStudying: (value: boolean) => void };
export default function LearningCyclePanel({ actor, gateway, planId, readOnly, onReadOnly, onStudying }: Props) {
  const [data, setData] = useState<CycleProgress | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [version, setVersion] = useState(0);
  const generation = useRef(0);
  const posting = useRef(false);
  const attemptedRecommendation = useRef<string>();
  const pending = useRef<{ payload: string; id: string }>();
  const manager = actor.role === 'manager';
  const cycle = gateway.cycle!;
  const storageKey = 'hxy_learning_recommend:' + learningIdentity(actor) + ':' + planId;

  const closed = readOnly || !!data?.read_only;
  useEffect(() => { if (data?.read_only) onReadOnly(planId); }, [data?.read_only, planId, onReadOnly]);

  function current(epoch: number) {
    const user = gateway.currentActor();
    return generation.current === epoch && !!user && learningIdentity(user) === learningIdentity(actor);
  }

  useEffect(() => {
    const epoch = ++generation.current;
    setError('');
    void cycle.progress(actor, planId).then(value => { if (current(epoch)) setData(value); })
      .catch(reason => { if (current(epoch)) setError(reason instanceof Error ? reason.message : '未能读取复练进度'); });
    return () => { generation.current++; };
  }, [actor, cycle, planId, version]);

  async function submit(body: CycleInput) {
    const epoch = generation.current;
    if (closed || posting.current || !current(epoch) || !data || body.kind !== data.stage) return;
    const expected_stage_token = data.stage_token;
    const payload = JSON.stringify([expected_stage_token, body]);
    if (pending.current?.payload !== payload) {
      let id = crypto.randomUUID() as string;
      if (body.kind === 'recommend') {
        try {
          const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null');
          if (saved?.token === expected_stage_token && typeof saved.id === 'string') id = saved.id;
          sessionStorage.setItem(storageKey, JSON.stringify({token: expected_stage_token, id}));
        } catch { /* The in-memory key still protects retries on this page. */ }
      }
      pending.current = { payload, id };
    }
    posting.current = true;
    setBusy(true);
    setError('');
    try {
      const next = await cycle.practice(actor, planId, { ...body, expected_stage_token, request_id: pending.current.id });
      if (!current(epoch)) return;
      pending.current = undefined;
      if (body.kind === 'recommend') {
        try { sessionStorage.removeItem(storageKey); } catch { /* The server accepted this recommendation. */ }
      }
      setNotice('');setData(next);
    } catch (reason) {
      if (!current(epoch)) return;
      const code = (reason as {code?: string}).code;
      if (code === 'LEARNING_CYCLE_STALE' || code === 'LEARNING_CYCLE_STAGE' || code === 'LEARNING_COURSE_UNAVAILABLE') {
        pending.current = undefined;
        setData(null);
        setNotice('学习进度已更新，请核对当前步骤。');
        setVersion(value => value + 1);
      } else setError(reason instanceof Error ? reason.message : '保存未确认，请重试。');
    } finally {
      posting.current = false;
      if (current(epoch)) setBusy(false);
    }
  }

  useEffect(() => {
    if (data?.stage !== 'recommend') return;
    if (!closed && !manager && attemptedRecommendation.current !== data.stage_token) {
      attemptedRecommendation.current = data.stage_token;
      void submit({ kind: 'recommend' });
    }
  }, [data?.stage, data?.stage_token, manager, closed]);
  const studying = !closed && !manager && (data?.stage === 'practice' || data?.stage === 'retest');
  useEffect(() => {
    onStudying(studying);
    return () => onStudying(false);
  }, [studying, onStudying]);

  return <section className="dl-cycle" aria-label="技能练习进度">
    {notice && <p role="status">{notice}</p>}
    {error && <div className="dl-error" role="alert">{error}<button disabled={busy} onClick={() => setVersion(v => v + 1)}>重新读取进度</button></div>}
    {!data ? !error && <p role="status">正在读取复练进度…</p> : <>
      <h2>{closed ? '原有学习记录' : cycleLabels[data.stage]}</h2>
      <p className="dl-muted">本课有效学习时长 · {studyTime(data.active_seconds)}</p>
      {data.first && <p>首次练习答对 {data.first.correct}/{data.first.total} 题</p>}
      {data.last_drill && <p role="status">最近一次针对性练习答对 {data.last_drill.correct}/{data.last_drill.total} 题{data.last_drill.correct < data.last_drill.total ? '，请结合练习提示再试一次。' : '。'}</p>}
      {data.last_retest && <p role="status">最近一次变式复测答对 {data.last_retest.correct}/{data.last_retest.total} 题{data.last_retest.correct < data.last_retest.total ? '，需要再练错题涉及的要点。' : '。'}</p>}
      {data.observation && <div className="dl-notes"><h3>店长上次现场复评 · {data.observation.passed ? '已通过' : '还需再练'}</h3><p>{data.observation.note}</p></div>}
      {closed ? <p>这版课程已停止学习，可查看原有记录。</p> : <>
      {data.stage === 'recommend' && (manager ? <p>技师进入本课后可领取针对性练习。</p>
        : busy ? <p role="status">正在按错题准备练习…</p> : <button className="dl-secondary" onClick={() => void submit({ kind: 'recommend' })}>读取针对性练习</button>)}
      {data.stage === 'practice' && <>
        <p className="dl-muted">{data.recommendation_source === 'ai' ? 'AI 教练根据答题情况选出了本课练习。' : '根据课程中的相关要点复练。'}</p>
        {manager ? data.drills.map(drill => <p key={drill.id}>{drill.title} · {drill.instruction}</p>)
          : <CycleQuiz key={'practice:' + data.stage_token} kind="practice" questions={data.drills} busy={busy} submit={submit}/>}
      </>}
      {data.stage === 'waiting' && <p>{data.due_date} 起可做另一组图题，届时从「每日学习」进入。</p>}
      {data.stage === 'retest' && (manager ? <p>已到复测日期，等待技师完成变式图题。</p>
        : <CycleQuiz key={'retest:' + data.stage_token} kind="retest" questions={data.questions} busy={busy} submit={submit}/>)}
      {data.stage === 'onsite' && (manager ? <><p>请在门店观察技师实际操作，完成观察后再记录。</p>
        <OnsiteObservation key={data.stage_token} busy={busy} submit={submit}/></> : <p>变式图题已通过，等待店长在门店观察实际操作并填写复评。</p>)}
      {data.stage === 'complete' && <p>本次学习与现场复评已完成。</p>}
      {data.stage === 'waiting' && <button className="dl-secondary" onClick={() => setVersion(v => v + 1)}>刷新复测安排</button>}
      </>}
    </>}
  </section>;
}
