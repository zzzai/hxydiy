import { useEffect, useState } from 'react';
import { ArrowRightOutlined } from '@ant-design/icons';
import { cycleLabels, followUpPlans, learnerTimes, studyTime, uniquePlans, type BoardRow } from './learningCycleModel';
import { learningIdentity, type LearningActor, type LearningGateway } from './learningModel';

export function useLearningBoard(actor: LearningActor, gateway: LearningGateway | undefined, enabled: boolean, keepSelected = false) {
  const scope = learningIdentity(actor);
  const [snapshot, setSnapshot] = useState<{ scope: string; rows: BoardRow[]; error: string }>();
  const visible = (enabled || keepSelected) && gateway?.cycle && snapshot?.scope === scope ? snapshot : undefined;
  const [loading, setLoading] = useState(false);
  const [version, setVersion] = useState(0);
  useEffect(() => {
    const cycle = gateway?.cycle;
    if (!cycle || !enabled) { if (!keepSelected) setSnapshot(undefined); setLoading(false); return; }
    let active = true;
    const current = () => {
      const user = gateway.currentActor();
      return active && !!user && learningIdentity(user) === learningIdentity(actor);
    };
    setLoading(true);
    setSnapshot(undefined);
    void cycle.board(actor).then(values => {
      if (current()) setSnapshot({ scope, rows: uniquePlans(values.filter(row => actor.role === 'manager' || row.staff_id === actor.id)), error: '' });
    }).catch(failure => {
      if (current()) setSnapshot({ scope, rows: [], error: failure instanceof Error ? failure.message : '学习跟进暂未读取成功' });
    }).finally(() => { if (current()) setLoading(false); });
    return () => { active = false; };
  }, [actor, gateway, enabled, version, scope, keepSelected]);
  return { rows: visible?.rows ?? [], loading: !!(gateway?.cycle && enabled && (loading || !visible)), error: visible?.error ?? '', retry: () => setVersion(value => value + 1) };
}

type Props = {
  actor: LearningActor; today: string; roster: Array<{ id: number; name: string }>;
  board: ReturnType<typeof useLearningBoard>; open: (id: string) => void;
};
export default function LearningProgressBoard({ actor, today, roster, board, open }: Props) {
  const manager = actor.role === 'manager';
  const people = learnerTimes(board.rows, roster);
  const plans = followUpPlans(board.rows, today);
  if (board.error) return <div className="dl-error" role="alert">{board.error}<button onClick={board.retry}>重新读取学习跟进</button></div>;
  if (board.loading && !board.rows.length) return <p className="dl-muted" role="status">正在读取学习时长和复测安排…</p>;
  return <section className="dl-cycle-board">
    {manager ? <details open><summary>各技师今日有效学习时长</summary>
      {people.length ? <ul className="dl-time-list">{people.map(person => <li key={person.id}>
        <span>{person.name}</span><strong>{studyTime(person.seconds)}</strong>
      </li>)}</ul> : <p className="dl-muted">本店还没有可查看的学习记录。</p>}
    </details> : <p className="dl-time-total">今日有效学习时长 <strong>{studyTime(people.find(p => p.id === actor.id)?.seconds ?? 0)}</strong></p>}
    {plans.length > 0 && <section className="dl-list"><h2>{manager ? '复练与现场跟进' : '我的复练与复测'}</h2>
      {plans.map(row => <button className="dl-row dl-cycle-row" key={row.plan_id} onClick={() => open('daily:' + row.plan_id)}>
        <span><small>{manager ? row.staff_name + ' · ' : ''}{row.learning_date} 安排</small><strong>{row.title}</strong>
          <span className="dl-muted">{cycleLabels[row.stage]}{row.due_date ? ' · 复测日期 ' + row.due_date : ''}</span></span>
        <ArrowRightOutlined aria-hidden/>
      </button>)}
    </section>}
  </section>;
}
