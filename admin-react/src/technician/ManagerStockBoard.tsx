import { useState } from 'react';
import { InboxOutlined } from '@ant-design/icons';
import { qty, stateNames, type Inventory, type StockProduct, type StockRow } from './managerInventory';

type Props = {busy: boolean; products: StockProduct[]; data?: Inventory; stale: boolean; open: (code: string) => void; traffic: () => void; purchase: () => void};
export default function ManagerStockBoard({busy, products, data, stale, open, traffic, purchase}: Props) {
  const [area, setArea] = useState('');
  const [category, setCategory] = useState('');
  const [filter, setFilter] = useState('all');
  const rows = new Map(data?.rows.map(row => [row.code, row]));
  const getArea = (row?: StockRow) => row?.rule?.area || row?.last_rule?.area || '';
  const areas = [...new Set(data?.rows.map(getArea).filter(Boolean))];
  const categories = [...new Set(products.map(item => item.category).filter(Boolean))];
  const low = data?.rows.filter(row => row.state === 'low') || [];
  const unsettled = new Set(['needs_rule','needs_count','missing_days','unit_changed','check_supply','recount','return_check']);
  const visible = products.filter(item => {
    const row = rows.get(item.code);
    return (!area || (area === '__unset__' ? !getArea(row) : getArea(row) === area))
      && (!category || category === item.category) && (filter === 'all' || (filter === 'low' ? row?.state === 'low' : row && unsettled.has(row.state)));
  });
  const closed = data?.recent_guests.find(item => item.day === data.business_day);
  return <div className="stock-board">
    {data && <><div className="stock-overview">
      <div><small>库存预警</small><h2>{low.length ? low.length + ' 种需要补货' : data.rows.some(r => r.estimate != null) ? '暂无明确补货建议' : '等待门店实盘'}</h2>
        {low.length > 0 && <p>{low.slice(0, 2).map(row => products.find(p => p.code === row.code)?.name || row.code).join('、')}{low.length > 2 ? '等' : ''}</p>}
        {!low.length && <p>{data.rows.filter(row => row.estimate != null).length} / {products.length} 种已有库存估算</p>}
      </div>{low.length > 0 && !stale && <button className="stock-primary" onClick={purchase}>去补货</button>}
    </div>
    <button className="stock-traffic" onClick={traffic} disabled={busy}><span><strong>全店客量日结</strong><small>{data.business_day} · {closed ? '已登记 ' + closed.guests + ' 人' : '尚未登记'}</small></span>登记与更正 ›</button></>}
    <div className="stock-catalog-head"><h2>门店货品</h2><span>目录共 {products.length} 种</span></div>
    <div className={data ? "stock-filters with-state" : "stock-filters"}>
      <label>存放区域<select value={area} onChange={e => setArea(e.target.value)}><option value="">全部区域</option>{areas.map(v => <option key={v}>{v}</option>)}
        {data && <option value="__unset__">未设区域</option>}</select></label>
      <label>供货品类<select value={category} onChange={e => setCategory(e.target.value)}><option value="">全部品类</option>{categories.map(v => <option key={v}>{v}</option>)}</select></label>
      {data && <label>库存状态<select value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="all">全部状态</option><option value="low">需补货</option><option value="check">待核对</option></select></label>}
    </div>
    <div className="stock-grid">{visible.map(item => {
      const row = rows.get(item.code);
      return <button className="stock-tile" key={item.code} onClick={() => open(item.code)}>
        <div className="stock-thumbnail">{item.image?.startsWith('data:image/webp;base64,') ? <img src={item.image} alt="" loading="lazy" /> : <InboxOutlined />}
          {row?.state === 'low' && <small>需补货</small>}</div>
        <span className="stock-tile-body"><small>{getArea(row) || item.category || '未设区域'}</small>
          <strong>{item.name}</strong><span>{item.spec || item.unit}</span>
          <b>{row?.state === 'return_check' ? stateNames.return_check : row?.estimate != null ? '估余 ' + qty(row.estimate) + ' ' + row.rule?.stock_unit : row ? stateNames[row.state] || '待核对' : '库存待读取'}</b>
          {row?.state === 'low' && <em>建议补 {qty(row.recommended_packs)} {item.unit}</em>}
        </span></button>;
    })}</div>
    {!visible.length && <p>{products.length ? '当前筛选下没有货品' : '本店供货目录暂无商品'}</p>}
  </div>;
}
