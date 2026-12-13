import { useEffect, useState } from 'react';
import { RightOutlined } from '@ant-design/icons';
import { client } from '../api';
import { useTechnicianSession } from './useTechnicianSession';

type WindowCount = { eligible: number; returned: number };
type Evaluation = { test_start: string; through: string; scored: number; model_hits: number; last_project_hits: number; abstained: number };
export type Outcomes = { project_evaluation?: Evaluation; identified: number; repeat_visitors: number; return_7: WindowCount; return_30: WindowCount;
  repeat_30: WindowCount; retained_31_60: WindowCount; partial: boolean };
type Bill = { occurred_at: string; settled_cents: number | null; projects: { name: string; quantity: number | null }[] };
type Profile = { member_id: number; store_id: number; since: string | null; through: string | null; total: number;
  visit_days: number; has_conflicts: boolean; items: Bill[] };
const limit = 5;

function rate({eligible, returned}: WindowCount) {
  return eligible ? `${(100 * returned / eligible).toFixed(1)}% · ${returned}/${eligible} 人` : '暂无观察满期的顾客';
}

export function StoreOutcomes({values}: {values: Outcomes}) {
  const model = values.project_evaluation;
  return <details className="jade-member-row jade-paper"><summary><div><strong>本店回访与复购</strong>
    <small>{values.identified} 人有可识别记录 · {values.repeat_visitors} 人在不同日期到店</small></div>
    <RightOutlined aria-hidden="true" /></summary>
    <div className="jade-facts">
      <p>7 天内回店　{rate(values.return_7)}</p><p>30 天内回店　{rate(values.return_30)}</p>
      <p>30 天内复购　{rate(values.repeat_30)}</p><p>第 31–60 天留存　{rate(values.retained_31_60)}</p>
      <small>从本期首次可见服务日算起，同日多单算一天。复购仅看金额大于零的服务日。分母只含已观察满期的人。</small>
      {values.partial && <small>仅统计可确认归属的记录，退款和部分账单未完整关联，不能代表全店。</small>}
      {model && <section className="jade-consumption"><strong>下次项目预测 · 内部试算</strong>
        <small>{model.test_start} 至 {model.through} · 只看已回店的顾客</small>
        {model.scored ? <p>共预测 {model.scored} 人，模型猜中 {model.model_hits} 人，沿用上次项目猜中 {model.last_project_hits} 人。</p>
          : <p>没有足够的历史记录可比较。</p>}
        <small>{model.abstained > 0 && model.abstained + ' 人没有明确推荐。'}未发送推荐，无法据此判断营销效果。</small></section>}
    </div></details>;
}

export default function ManagerMemberProfile({storeId, memberId}: {storeId: number; memberId: number}) {
  const current = useTechnicianSession();
  const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [data, setData] = useState<Profile>();
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    setFailed(false); setData(undefined);
    client.get<Profile>(`/admin/v2/manager/member-profile/${memberId}`, {params: {offset, limit}, signal: controller.signal})
      .then(({data}) => {
        if (data.store_id !== storeId || data.member_id !== memberId) throw new Error('Profile mismatch');
        if (!controller.signal.aborted && current()) setData(data);
      }).catch(() => { if (!controller.signal.aborted && current()) setFailed(true); });
    return () => controller.abort();
  }, [memberId, storeId, current, offset, attempt]);

  if (failed) return <p role="alert">本店消费记录暂未加载 <button className="jade-link" onClick={() => setAttempt(n => n + 1)}>重试</button></p>;
  if (!data || data.member_id !== memberId || data.store_id !== storeId) return <p role="status">正在读取本店消费…</p>;
  return <section className="jade-consumption" aria-label="本店消费记录">
    <strong>本店消费 · {data.total} 笔</strong>
    {data.through && <small>{data.since} 至 {data.through} · 到店 {data.visit_days} 天</small>}
    {data.has_conflicts && <small>已排除归属或金额有冲突的账单。</small>}
    {data.items.map((item, i) => <div className="jade-bill" key={i}>
      <span>{item.projects.map(p => p.name + (p.quantity != null && p.quantity !== 1 ? ' × ' + p.quantity : '')).join('、') || '到店服务'}
        <small>{new Date(item.occurred_at).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai', hour12: false})}</small></span>
      <b>{item.settled_cents == null ? '金额未记录' : '¥' + (item.settled_cents / 100).toFixed(2)}</b>
    </div>)}
    {data.total > limit && <div className="jade-pagination">
      <button disabled={offset === 0} onClick={() => setOffset(n => n - limit)}>上一页</button>
      <span>{offset / limit + 1} / {Math.ceil(data.total / limit)}</span>
      <button disabled={offset + limit >= data.total} onClick={() => setOffset(n => n + limit)}>下一页</button></div>}
    <small>{data.total ? '智荟宝服务单结账金额，未扣除后续退款。' : '尚无可确认归属的本店服务单。'}</small>
  </section>;
}
