import { useEffect, useState } from 'react';
import { RightOutlined, SearchOutlined } from '@ant-design/icons';
import { client } from '../api';
import { useTechnicianSession } from './useTechnicianSession';
import ManagerMemberProfile, { StoreOutcomes, type Outcomes } from './ManagerMemberProfile';
import ManagerMemberLookup from './ManagerMemberLookup';
import ManagerCouponHistoryView from './ManagerCouponHistoryView';
import { dueForManager, displayTime, type Followup } from './memberFollowups';

export type MemberSection = 'followups' | 'coupons' | 'reviews';
type Insight = { id: number; member: string; cards: string[]; stage: 'returning' | 'first_visible' | 'card_only' | 'unavailable';
  strategy: 'service_first' | 'second_visit' | 'observe'; visit_days: number; latest: string | null };
type Page = { store_id: number; total: number; items: Insight[]; outcomes?: Outcomes | null; coverage: { start: string; through: string; complete: boolean } | null };
const stages = { returning: '已有复访', first_visible: '有一次消费日记录', card_only: '仅见持卡', unavailable: '消费归属尚不明确' };
const strategies = { service_first: '先履行服务约定', second_visit: '可考虑二访邀请', observe: '继续观察' };
const cardNames: Record<string, string> = { annual: '年卡', stored: '储值卡' };
const pageSize = 12;

function MemberInsights({storeId}: {storeId: number}) {
  const [page, setPage] = useState<Page>();
  const [open, setOpen] = useState<number>();
  const [offset, setOffset] = useState(0);
  const [attempt, setAttempt] = useState(0);
  const [failed, setFailed] = useState(false);
  const current = useTechnicianSession();
  useEffect(() => {
    const controller = new AbortController();
    setPage(undefined); setOpen(undefined); setFailed(false);
    client.get<Page>('/admin/v2/manager/member-insights', {params: {offset, limit: pageSize}, signal: controller.signal})
      .then(({data}) => {
        if (data.store_id !== storeId) throw new Error('Store mismatch');
        if (!controller.signal.aborted && current()) setPage(data);
      }).catch(() => { if (!controller.signal.aborted && current()) setFailed(true); });
    return () => controller.abort();
  }, [storeId, offset, attempt, current]);
  if (failed) return <div role="alert" className="jade-note">会员分析暂未加载 <button className="jade-link" onClick={() => setAttempt(n => n + 1)}>重试</button></div>;
  if (!page) return <p className="jade-note" role="status">正在读取本店会员记录…</p>;
  return <><section className="daily-callout">
    <small>{page.coverage ? '消费记录截至 ' + page.coverage.through + ' · 自 ' + page.coverage.start + ' 起' : '本店暂无已同步的消费记录'}</small>
    <strong>{page.total ? '符合分析条件的会员 ' + page.total + ' 人' : '当前没有符合分析条件的会员'} · 营销短信未启用</strong>
    {!page.coverage?.complete ? <p>消费记录尚未同步完整，暂不推荐复访。已约定的服务照常跟进。</p>
      : page.total > 0 && <p>点开会员，查看消费依据与跟进建议。</p>}
  </section>
    {page.outcomes && <StoreOutcomes values={page.outcomes} />}
    {page.items.map(item => <details className="jade-member-row" key={item.id} open={open === item.id}>
      <summary onClick={e => { e.preventDefault(); setOpen(open === item.id ? undefined : item.id); }}><div><strong>{item.member}</strong>
      <small>{item.cards.map(c => cardNames[c] || c).join(' / ')} · {stages[item.stage]}{item.latest && ' · ' + item.latest}</small></div><RightOutlined aria-hidden="true" /></summary>
      <div className="jade-facts"><strong>{strategies[item.strategy]}</strong>
        <p>{item.stage === 'unavailable' ? '账单归属有冲突，暂缓依据消费制定策略。' : item.latest
          ? '本期有 ' + item.visit_days + ' 个可核实的消费日，最近一次为 ' + item.latest + '。'
          : '当前资料里没有可关联的消费日期。'}</p>
        {item.strategy === 'second_visit' && <p>建议话术草稿：上次到店的体验怎么样？如果还想预约，门店可以帮您安排。</p>}
        <small>仅供店长查看 · 未发送短信</small>
        {open === item.id && <ManagerMemberProfile storeId={storeId} memberId={item.id} />}</div></details>)}
    {page.total > pageSize && <div className="jade-pagination"><button disabled={!offset} onClick={() => setOffset(n => Math.max(0, n - pageSize))}>上一页</button>
      <span>{Math.floor(offset / pageSize) + 1} / {Math.ceil(page.total / pageSize)}</span>
      <button disabled={offset + pageSize >= page.total} onClick={() => setOffset(n => n + pageSize)}>下一页</button></div>}
  </>;
}

type Props = {storeId: number; section: MemberSection; change: (v: MemberSection) => void; commitments?: Followup[];
  permitted?: boolean; error: boolean; retry: () => void; openTask: (id: string) => void; followups: () => void;
  reviews: () => void; createCoupon: () => void; couponBusy: boolean; redeem: () => void; asOf?: string};
export default function ManagerMemberHome({storeId, section, change, commitments, permitted, error, retry, openTask, followups, reviews, createCoupon, couponBusy, redeem, asOf}: Props) {
  const [search, setSearch] = useState(false);
  const [delivery, setDelivery] = useState(false);
  const due = asOf ? commitments?.filter(item => dueForManager(item, asOf))
    .sort((a, b) => Date.parse(a.due_at!) - Date.parse(b.due_at!)) : undefined;
  const coupons = section === 'coupons';
  return <div className="jade-page">
    <div className="jade-segment" role="group" aria-label="会员业务"><button aria-pressed={!coupons} onClick={() => change('followups')}>会员跟进</button>
      <button aria-pressed={coupons} onClick={() => change('coupons')}>券记录</button></div>
    {coupons ? <><div className="jade-section-head"><h2>本店优惠券</h2></div><div className="jade-actions">
      <button onClick={redeem}>核验券码</button><button disabled={couponBusy} onClick={createCoupon}>生成领券海报</button></div>
      <ManagerCouponHistoryView embedded /></> : <>
      <div className="jade-section-head"><h2>我的到期约定{permitted && due && !error ? ' · ' + due.length : ''}</h2>
        <button className="jade-link" aria-expanded={search} onClick={() => setSearch(!search)}><SearchOutlined aria-hidden="true" />{search ? '收起搜索' : '搜索会员'}</button></div>
      {search && <ManagerMemberLookup key={storeId} storeId={storeId}/>}

      <section className="jade-paper">{error ? <p className="jade-note" role="alert">跟进名单暂未加载 <button className="jade-link" onClick={retry}>重试</button></p>
        : permitted === false ? <p className="jade-note">当前账号未开放本店回访。</p>
        : !due || permitted == null ? <p className="jade-note" role="status">正在读取本店跟进安排…</p>
        : due.length ? due.slice(0, 3).map(item => <button key={item.id} className="jade-row" onClick={() => openTask(item.id)}>
          <span><strong>{item.member_label}</strong><small>{item.reason} · {displayTime(item.due_at!)}</small></span><RightOutlined aria-hidden="true" /></button>)
        : <p className="jade-note">暂无需要你跟进的到期约定。</p>}
        {permitted && <button className="jade-row" onClick={followups}><span>全部服务约定</span><RightOutlined aria-hidden="true" /></button>}</section>
      <button className="jade-row jade-paper" onClick={reviews}><span>顾客评价</span><RightOutlined aria-hidden="true" /></button>
      {permitted && <><div className="jade-section-head"><h2>会员消费与复访</h2></div><MemberInsights key={storeId} storeId={storeId}/></>}
      <button className="jade-row" aria-expanded={delivery} onClick={() => setDelivery(!delivery)}><span>发送与回店</span><span>{delivery ? '收起' : '查看记录'}</span></button>
      {delivery && <p className="jade-note">暂无本系统的营销短信回执，回店次数无法归因到短信。</p>}
    </>}
  </div>;
}
