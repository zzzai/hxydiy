import { useEffect, useState } from 'react';
import { client } from '../api';
import type { Supply } from './ManagerSupplyShelf';

const statuses: Record<string,string> = {PENDING:'待确认', CONFIRMED:'已确认', PARTIALLY_SHIPPED:'部分发货', SHIPPED:'已发货', RECEIVED:'已收货', COMPLETED:'已完成', CANCELLED:'已取消'};
const buckets = { '待发货': ['PENDING','CONFIRMED'], '在途': ['PARTIALLY_SHIPPED','SHIPPED'], '历史': ['RECEIVED','COMPLETED','CANCELLED'] } as const;
function OriginalPurchase({ number, storeId, open }: { number: string; storeId: number; open: (number: string) => void }) {
  const [linked, setLinked] = useState<boolean>();
  const [failed, setFailed] = useState(false);
  const [attempt, retry] = useState(0);
  useEffect(() => {
    let current = true;
    setFailed(false);
    client.get('/admin/v2/manager/supply/purchases/orders/' + encodeURIComponent(number)).then(({data}) => {
      const purchase = data.purchase;
      if (current) setLinked(Boolean(purchase && purchase.store_id === storeId && purchase.receipt?.order_no === number));
    }).catch(() => { if (current) setFailed(true); });
    return () => { current = false; };
  }, [number, storeId, attempt]);
  if (failed) return <div className="stock-notice">采购关联暂未读取<button onClick={() => retry(n => n + 1)}>重试</button></div>;
  if (!linked) return null;
  return <button className="stock-primary" onClick={() => open(number)}>查看采购与到货批次</button>;
}
export default function ManagerSupplyOrders({shelf, focus, time, openPurchase}: {shelf: Supply; focus?: string; time: (value:string) => string; openPurchase: (number:string) => void}) {
  const [filter, setFilter] = useState('全部');
  const [expanded, setExpanded] = useState<Record<string, boolean>>(() => focus ? {[focus]: true} : {});
  const allowed: readonly string[] | undefined = buckets[filter as keyof typeof buckets];
  const visible = shelf.orders.filter(o => !allowed || allowed.includes(o.status)).sort((a, b) => Number(b.number === focus) - Number(a.number === focus));
  return <section><h2>本店供货订单</h2><p className="stock-caption">此处为供货原单状态。从本店采购申请发出的批次，可在采购下单中核对实收。</p>
    <div role="group" aria-label="原单状态" className="stock-filter-tabs">{['全部', ...Object.keys(buckets)].map(item =>
      <button key={item} aria-pressed={filter === item} onClick={() => setFilter(item)}>{item}</button>)}</div>
    {focus && !shelf.orders.some(o => o.number === focus) && <p role="status">{focus} 尚未出现在本次供货资料中。</p>}
    {visible.map(o => <details key={o.number} open={expanded[o.number] || false} className="stock-order" onToggle={event => {
      const opened = event.currentTarget.open;
      setExpanded(previous => !!previous[o.number] === opened ? previous : {...previous,[o.number]:opened});
    }}>
      <summary><strong>{o.number}</strong> · 原单{statuses[o.status] || '状态待核对'}</summary><small>单据更新于 {time(o.updated_at)}</small>
      {o.lines.map((line,i) => <p key={line.code+i}><strong>{line.name || line.code}</strong> · 下单 {line.ordered} {line.unit}，已发 {line.shipped} {line.unit}</p>)}
      {expanded[o.number] && <OriginalPurchase number={o.number} storeId={shelf.store_id} open={openPurchase} />}
    </details>)}
    {!visible.length && <p>当前资料中没有相应的本店供货订单</p>}
  </section>;
}
