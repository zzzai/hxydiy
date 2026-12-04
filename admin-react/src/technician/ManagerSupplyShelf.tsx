import { useEffect, useState } from 'react';
import { client } from '../api';

export const supplyPath = '/admin/v2/manager/supply/shelf';
const statuses: Record<string, string> = {PENDING:'待确认', CONFIRMED:'已确认', PARTIALLY_SHIPPED:'部分发货', SHIPPED:'已发货', RECEIVED:'已收货', COMPLETED:'已完成', CANCELLED:'已取消'};
const storeTime = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
});
function shownTime(value: string) {
  const when = Date.parse(value);
  return Number.isFinite(when) ? storeTime.format(when) : '未记录';
}
export type Supply = {
  available: boolean; store_id: number; store_code: string; as_of: string; stale: boolean;
  products: {code: string; name: string; spec: string; unit: string; category: string; image: string | null}[];
  orders: {number: string; status: string; updated_at: string; lines: {code: string; name: string; unit: string; ordered: number; shipped: number}[]}[];
};
export default function ManagerSupplyShelf({storeId, order}: {storeId: number; order?: string}) {
  const [shelf, setShelf] = useState<Supply>();
  const [error, setError] = useState('');
  const [attempt, retry] = useState(0);
  const [category, setCategory] = useState('');
  useEffect(() => {
    let active = true;
    setError(''); setShelf(undefined);
    void client.get<Supply>(supplyPath).then(({data}) => {
      if (data.store_id !== storeId) throw new Error('Store mismatch');
      if (active) setShelf(data);
    }).catch(() => { if (active) setError('供货资料加载失败'); });
    return () => { active = false; };
  }, [storeId, attempt]);
  if (error) return <div className="agenda-status">{error}<button onClick={() => retry(i => i + 1)}>重试</button></div>;
  if (!shelf) return <p role="status">正在读取本店供货资料…</p>;
  if (!shelf.available) return <p>本店暂未接入供货资料。</p>;
  const categories = [...new Set(shelf.products.map(item => item.category).filter(Boolean))];
  const orders = [...shelf.orders].sort((a,b) => Number(b.number === order) - Number(a.number === order));
  const ordersView = <section><h2>本店供货订单</h2>{orders.map(row => <details key={row.number} open={row.number === order || undefined} className="agenda-detail">
    <summary>{row.number} · {statuses[row.status] || '状态待核对'}</summary>
    <small>单据更新于 {shownTime(row.updated_at)}</small>
    {row.lines.map((line, i) => <p key={line.code + i}><strong>{line.name || line.code}</strong> · 下单 {line.ordered} {line.unit}，已发 {line.shipped} {line.unit}</p>)}
  </details>)}{!orders.length && <p>当前资料中没有本店供货订单</p>}</section>;
  return <div className="manager-shelf"><p className="agenda-status">{shelf.stale ? '供货资料更新延迟，上次更新于 ' : '供货资料更新于 '}{shownTime(shelf.as_of)}</p>
    {order && ordersView}<h2>供货目录</h2><p>按供货品类查看。本店库位、区域和库存数量暂未接入。</p>
    <div className="agenda-links" role="group" aria-label="供货品类">{['', ...categories].map(c => <button key={c}
      aria-pressed={category === c} onClick={() => setCategory(c)}>{c || '全部'}</button>)}</div>
    <div className="shelf-products">{shelf.products.filter(p => !category || p.category === category).map(p => <details key={p.code} className="shelf-product">
      <summary>{p.image?.startsWith('data:image/webp;base64,') && <img loading="lazy" src={p.image} alt={p.name} />}
        <strong>{p.name}</strong><small>{[p.spec, p.unit && '单位 ' + p.unit].filter(Boolean).join(' · ')}</small></summary>
      <small>货号 {p.code} · {p.category || '未分类'}</small></details>)}</div>
    {!shelf.products.length && <p>当前资料中没有可展示的供货商品</p>}{!order && ordersView}</div>;
}
