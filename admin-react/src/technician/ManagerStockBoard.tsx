import { useState } from 'react';
import { InboxOutlined } from '@ant-design/icons';
import { qty, stateNames, type Inventory, type StockProduct, type StockRow } from './managerInventory';

type Props = {busy: boolean; products: StockProduct[]; data?: Inventory; stale: boolean; open: (code: string) => void; count: (code: string) => void; traffic: () => void; purchase: () => void};
export default function ManagerStockBoard({busy, products, data, stale, open, count, traffic, purchase}: Props) {
  const [area, setArea] = useState('');
  const [category, setCategory] = useState('');
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');
  const counting = filter === 'uncounted';
  const rows = new Map(data?.rows.map(row => [row.code, row]));
  const getArea = (row?: StockRow) => row?.rule?.area || row?.last_rule?.area || '';
  const areas = [...new Set(data?.rows.map(getArea).filter(Boolean))];
  const categories = [...new Set(products.map(item => item.category).filter(Boolean))];
  const low = data?.rows.filter(row => row.state === 'low') || [];
  const counted = data?.rows.filter(row => row.count_id).length || 0;
  const left = data ? data.rows.length - counted : 0;
  const unsettled = new Set(['needs_rule','needs_count','missing_days','unit_changed','check_supply','recount','return_check','rule_gap']);
  const allEstimated = !!data?.rows.length && data.rows.every(row => row.estimate != null && !unsettled.has(row.state));
  const query = search.trim().toLowerCase();
  function startCounting() {
    setArea(''); setCategory(''); setSearch(''); setFilter('uncounted');
  }
  const visible = products.filter(item => {
    const row = rows.get(item.code);
    return (!area || (area === '__unset__' ? !getArea(row) : getArea(row) === area))
      && (!category || category === item.category)
      && (!counting || (!!row && !row.count_id && (!query || (item.name + ' ' + item.code).toLowerCase().includes(query))))
      && (counting || filter === 'all' || (filter === 'low' ? row?.state === 'low' : row && unsettled.has(row.state)));
  });
  const closed = data?.recent_guests.find(item => item.day === data.business_day);
  return <div className="stock-board">
    {data && <><div className="stock-overview">
      <div><small>{low.length || allEstimated ? '库存预警' : '期初盘点'}</small><h2>{low.length ? low.length + ' 种需要补货'
        : left ? '还有 ' + left + ' 种待盘' : allEstimated ? '暂无需要补货的货品' : data.rows.length ? '期初盘点已完成' : '暂无货品'}</h2>
        {low.length > 0 && <p>{low.slice(0, 2).map(row => products.find(p => p.code === row.code)?.name || row.code).join('、')}{low.length > 2 ? '等' : ''}</p>}
        {!low.length && <p>已实盘 {counted} / {data.rows.length} 种</p>}
      </div>{low.length > 0 && !stale ? <button className="stock-primary" onClick={purchase}>去补货</button>
        : left > 0 && !counting && !stale && <button className="stock-primary" disabled={busy} onClick={startCounting}>{counted ? '继续盘点' : '开始盘点'}</button>}
    </div>
    <button className="stock-traffic" onClick={traffic} disabled={busy}><span><strong>全店客量日结</strong><small>{data.business_day} · {closed ? '已登记 ' + closed.guests + ' 人' : '尚未登记'}</small></span>登记与更正 ›</button></>}
    <div className="stock-catalog-head"><h2>{counting ? '待盘货品' : '门店货品'}</h2>
      {counting ? <button className="stock-list-action" onClick={() => setFilter('all')}>查看全部</button>
        : low.length > 0 && left > 0 && !stale ? <button className="stock-list-action" disabled={busy} onClick={startCounting}>继续盘点</button>
        : <span>目录共 {products.length} 种</span>}</div>
    {counting && <label className="stock-count-search">查找待盘货品<input type="search" placeholder="商品名或货号" value={search} onChange={e => setSearch(e.target.value)} /></label>}
    <div className={data ? "stock-filters with-state" : "stock-filters"}>
      <label>存放区域<select value={area} onChange={e => setArea(e.target.value)}><option value="">全部区域</option>{areas.map(v => <option key={v}>{v}</option>)}
        {data && <option value="__unset__">未设区域</option>}</select></label>
      <label>供货品类<select value={category} onChange={e => setCategory(e.target.value)}><option value="">全部品类</option>{categories.map(v => <option key={v}>{v}</option>)}</select></label>
      {data && <label>库存状态<select value={filter} onChange={e => setFilter(e.target.value)}>
        <option value="all">全部状态</option><option value="uncounted">尚未实盘</option><option value="low">需补货</option><option value="check">待核对</option></select></label>}
    </div>
    <div className="stock-grid">{visible.map(item => {
      const row = rows.get(item.code);
      return <button className="stock-tile" key={item.code} disabled={counting && (busy || stale)} onClick={() => counting ? count(item.code) : open(item.code)}>
        <div className="stock-thumbnail">{item.image?.startsWith('data:image/webp;base64,') ? <img src={item.image} alt="" loading="lazy" /> : <InboxOutlined />}
          {row?.state === 'low' && <small>需补货</small>}</div>
        <span className="stock-tile-body"><small>{getArea(row) || item.category || '未设区域'}</small>
          <strong>{item.name}</strong><span>{item.spec || item.unit}</span>
          <b>{row?.state === 'return_check' ? stateNames.return_check : row?.estimate != null ? '估余 ' + qty(row.estimate) + ' ' + row.rule?.stock_unit
            : row?.state === 'needs_rule' && row.count_id ? '实盘 ' + qty(row.counted) + ' ' + (row.counted_unit || row.rule?.stock_unit || '')
            : row && !row.count_id ? '尚未实盘' : row ? stateNames[row.state] || '待核对' : '库存待读取'}</b>
          {row?.state === 'low' && <em>建议补 {qty(row.recommended_packs)} {item.unit}</em>}
        </span></button>;
    })}</div>
    {!visible.length && <p>{counting && left === 0 ? '本店目录内的货品都已实盘。'
      : products.length ? '当前筛选下没有货品' : '本店供货目录暂无商品'}</p>}
  </div>;
}
