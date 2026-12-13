import { useRef, useState, type FormEvent } from 'react';
import { getMembershipEntitlements, getUsers } from '../api';
import { explainMemberCard, type MembershipExplanation } from '../memberCards';
import ManagerMemberProfile from './ManagerMemberProfile';
import { useTechnicianSession } from './useTechnicianSession';

type Member = {id: number; nickname: string; phone_masked: string; has_store_membership: boolean};
function localStamp(value: string) {
  return new Intl.DateTimeFormat('zh-CN', {timeZone: 'Asia/Shanghai', year: 'numeric', month: '2-digit',
    day: '2-digit', hour: '2-digit', minute: '2-digit', hour12: false}).format(new Date(value));
}

export default function ManagerMemberLookup({storeId}: {storeId: number}) {
  const [term, setTerm] = useState('');
  const [rows, setRows] = useState<Member[]>([]);
  const [page, setPage] = useState(0);
  const [total, setTotal] = useState(0);
  const [selected, setSelected] = useState<Member>();
  const [rights, setRights] = useState<MembershipExplanation>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const current = useTechnicianSession();
  const request = useRef(0);
  const reset = () => { ++request.current; setRows([]); setPage(0); setTotal(0); setSelected(undefined); setRights(undefined); setBusy(false); setError(''); };
  async function search(next: number, event?: FormEvent) {
    event?.preventDefault();
    if (!term.trim()) return;
    reset(); const key = request.current; setBusy(true);
    try {
      const {data} = await getUsers({search: term.trim(), page: next, page_size: 10});
      if (current() && key === request.current) {
        const items = data.items.map((row: Member) => ({
          ...row, nickname: row.nickname?.replace(/(1[3-9]\d)\d{4}(\d{4})/g, '$1****$2'),
        }));
        setRows(items); setTotal(data.total); setPage(next);
      }
    } catch { if (current() && key === request.current) setError('查询失败，请重新查询'); }
    finally { if (current() && key === request.current) setBusy(false); }
  }
  async function select(row: Member) {
    const key = ++request.current;
    setSelected(row); setRights(undefined); setError(''); setBusy(true);
    try {
      const {data} = await getMembershipEntitlements(row.id);
      if (data.store_id !== storeId) throw new Error('Wrong store');
      if (current() && key === request.current) setRights(data);
    } catch { if (current() && key === request.current) setError('权益暂未加载，请重新选择会员'); }
    finally { if (current() && key === request.current) setBusy(false); }
  }
  return <section className="manager-member-search"><form onSubmit={event => void search(1, event)}>
    <input aria-label="查本店会员" placeholder="输入昵称或手机号查本店会员" value={term}
      onChange={event => { reset(); setTerm(event.target.value); }} /><button disabled={!term.trim() || busy}>查询</button></form>
    {error && <p role="alert">{error}</p>}{busy && <p role="status">正在查询…</p>}
    {!!page && !rows.length && <p>本店没有匹配的顾客记录</p>}
    {rows.map(row => <button key={row.id} className="agenda-row" onClick={() => void select(row)}>
      <span><strong>{row.nickname || '顾客'} · {row.phone_masked}</strong><small>{row.has_store_membership ? '本店会员权益有效' : '暂无有效本店权益'}</small></span>›</button>)}
    {total > 10 && <div className="agenda-links"><button disabled={page <= 1} onClick={() => void search(page - 1)}>上一页</button>
      <span>{page} / {Math.ceil(total / 10)}</span><button disabled={page * 10 >= total} onClick={() => void search(page + 1)}>下一页</button></div>}
    {rights && selected && <section className="member-rights"><h3>{selected.nickname} · 本店权益</h3>
      {rights.legacy_active && <p>原有会员权益有效</p>}
      {rights.cards.map((card, i) => { const info = explainMemberCard(card); return <p key={i}>{info.kind} · {info.state}
        <small>{card.expires_at ? '到期 ' + localStamp(card.expires_at).split(' ')[0] : info.expiry}</small>
        {card.card_type === 'stored' && (card.balance_cents == null
          ? <small>余额记录有差异，请以智荟宝为准</small>
          : <small>{card.balance_status === 'observed' ? '同步余额' : '卡面记录'} ¥{(card.balance_cents / 100).toFixed(2)}
            {card.recorded_at && ' · ' + localStamp(card.recorded_at)} · 非实时</small>)}</p>; })}
      {!rights.cards.length && !rights.legacy_active && <p>本店暂无已登记权益</p>}
      {rights.cards.length > 0 && <ManagerMemberProfile key={selected.id} storeId={storeId} memberId={selected.id} />}</section>}
  </section>;
}
